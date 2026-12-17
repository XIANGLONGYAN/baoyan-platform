import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { qrDeadline } from '../xiaohongshu/api';
import { ApiError, errorMessage as requestErrorMessage, request } from '../../shared/http';

type Login = {status: 'logged_in' | 'not_logged_in' | 'unknown'};
type Code = {qr_id: string; image: string; expires_at: number};
type QrResponse = Code | {qr_id: null; image: null; expires_at: null};
const endpoint = '/xhs/connection';
const pollInterval = 3000;
const failureBackoff = 8000;
// The server's QR request has a 35-second bound. Allow transport overhead too.
const qrRequestTimeout = 45000;
function probeBusy(error: unknown) {
  return error instanceof ApiError && error.status === 429 && error.code === 'LOGIN_PROBE_BUSY';
}
function unsupported(error: unknown) {
  return error instanceof ApiError && (error.status === 404 || error.code === 'PERSONAL_SESSIONS_UNAVAILABLE');
}

type LocalStatus = {confirmed:boolean; open?:boolean; closedAfterRefresh:()=>Promise<boolean>};
type Props = {owner: string; localStatus?: LocalStatus; collection?: boolean; recovery?: ReactNode; openingWindow?: boolean; windowUnknown?: boolean; refreshWindow?: ()=>void};
export default function PersonalLogin(props: Props) {
  if (props.localStatus) {
    return <LocalLogin key={JSON.stringify([props.owner,props.openingWindow,props.windowUnknown])}
      {...props} localStatus={props.localStatus} />;
  }
  return <OwnerLogin key={props.owner} {...props} />;
}

function LocalLogin({owner,openingWindow,recovery,localStatus}: Props & {localStatus: LocalStatus}) {
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const check = useMutation({
    mutationFn: async (): Promise<Login> => {
      // The user may have just closed the window before its next automatic check.
      if (!await localStatus.closedAfterRefresh() || !mounted.current) return {status: 'unknown'};
      return request<Login>(endpoint + '/status', {
        method: 'POST', expectedUser: owner, headers: {'X-Workspace-Local-Refresh':'1'},
        signal: AbortSignal.timeout(15000),
      });
    },
    retry: false, networkMode: 'always',
  });
  const {reset, isSuccess} = check;
  useEffect(() => { if (localStatus.open) reset(); }, [localStatus.open, reset]);
  useEffect(() => {
    if (!isSuccess) return;
    const timer = window.setTimeout(reset, 15000);
    return () => window.clearTimeout(timer);
  }, [isSuccess,reset]);
  const confirmed = localStatus.confirmed || (!localStatus.open && check.isSuccess && check.data.status === 'logged_in');
  if (openingWindow) return <>{recovery}</>;
  return <>
    <p role="status">{check.isPending ? '正在确认本人登录…'
      : confirmed ? '本人已登录'
      : localStatus.open ? '请在小红书窗口完成登录。'
      : check.isIdle ? '登录状态待确认' : '暂未确认，请打开小红书窗口查看。'}</p>
    {localStatus.confirmed && <p>关闭小红书登录窗口后，工作台就能在后台定时查新。</p>}
    {!confirmed && !check.isPending && recovery}
    <button type="button" disabled={check.isPending} onClick={() => check.mutate()}>刷新登录状态</button>
  </>;
}

function OwnerLogin({ owner, collection, recovery, openingWindow, windowUnknown, refreshWindow }: Props) {
  const [code, setCode] = useState<(Code & { deadline: number }) | null>(null);
  const [expired, setExpired] = useState(false);
  const qrRequest = useRef<AbortController | null>(null);
  const issuing = useRef(false);
  useEffect(() => () => { qrRequest.current?.abort(); }, []);
  const status = useQuery<Login>({queryKey: ['personal-xhs-status', owner], gcTime: 0,
    retry: (failures, error) => probeBusy(error) && failures < 2,
    retryDelay: failureBackoff,
    networkMode: 'always',
    // Returning from a second login tab should revalidate a stale result.
    // A live QR already has its own polling cadence; never double-probe it.
    refetchOnWindowFocus: ({state}) => !issuing.current && (!code || expired)
      && ((state.status === 'success' && state.data?.status === 'not_logged_in')
        || Date.now() - Math.max(state.dataUpdatedAt, state.errorUpdatedAt) >= failureBackoff),
    queryFn: ({signal}) => request<Login>(endpoint + '/status', {
      method: 'POST', signal: AbortSignal.any([signal, AbortSignal.timeout(14000)]),
    }),
    refetchInterval: ({state}) => {
      if (state.fetchStatus !== 'idle' || unsupported(state.error) || issuing.current) return false;
      // Only recheck a confirmed session while this panel is visible.
      if (state.status === 'success' && state.data?.status === 'logged_in') return 15000;
      if (!code) return false;
      if (expired) {
        // Never show an expired code again. A just-confirmed phone scan may
        // still be saving after the final probe at the display deadline.
        const elapsed = performance.now() - code.deadline;
        return elapsed >= 0 && elapsed < 5000 && state.status === 'success' ? 6000 : false;
      }
      const delay = state.status === 'error' ? failureBackoff : pollInterval;
      return performance.now() + delay < code.deadline ? delay : false;
    },
  });
  const {isFetching, refetch} = status;
  const reconcile = useCallback((controller: AbortController) => {
    // A probe that started before phone confirmation can finish after it.
    // Join it first, then ask once more only for a stale negative result.
    void refetch({cancelRefetch:false}).then(previous => {
      if (isFetching && previous.isSuccess && previous.data.status !== 'logged_in'
          && !controller.signal.aborted && qrRequest.current === controller) {
        void refetch({cancelRefetch:false});
      }
    });
  }, [isFetching, refetch]);
  useEffect(() => {
    if (!code || expired) return;
    const timeout = window.setTimeout(() => {
      if (issuing.current) return;
      setExpired(true);
      // A phone confirmation just before expiry may still be in flight.
      if (qrRequest.current) reconcile(qrRequest.current);
    }, Math.max(0, code.deadline - performance.now()));
    return () => clearTimeout(timeout);
  }, [code, expired, reconcile]);
  const issue = useMutation({
    networkMode: 'always',
    onSettled: () => { issuing.current = false; },
    mutationFn: async (previous: string | undefined) => {
      qrRequest.current?.abort();
      const controller = new AbortController();
      qrRequest.current = controller;
      let serverDate: number | undefined;
      const next = await request<QrResponse>(endpoint + '/qr' +
        (previous ? '?' + new URLSearchParams({replace_qr:previous}) : ''), {
        method:'POST', expectedUser: owner,
        onServerDate: value => { serverDate = value; },
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(qrRequestTimeout)]),
      });
      return {next, controller, deadline: qrDeadline(next.expires_at, serverDate)};
    },
    onSuccess: ({next, controller, deadline}) => {
      if (controller.signal.aborted || qrRequest.current !== controller) return;
      setCode(next.image ? {...next, deadline} : null);
      setExpired(deadline <= performance.now());
      if (!next.image) reconcile(controller);
    },
  });
  const logged = status.isSuccess && status.data.status === 'logged_in';
  useEffect(() => { if (logged && code) setCode(null); }, [logged, code]);
  // Local window login can work without a reachable QR collector.
  // Keep an existing QR alive if a poll fails during a phone scan.
  if (recovery && !code && !issue.isPending && !status.data &&
      status.error instanceof ApiError && status.error.status === 503 && status.error.code === 'LOGIN_CHECK_UNAVAILABLE') return <>
    {!openingWindow && <p role="status">{windowUnknown ? '本人登录状态待确认' : '请在本机窗口确认登录，扫码后自动更新。'}</p>}
    {recovery}
    {!openingWindow && <button type="button" onClick={()=>{refreshWindow?.();void status.refetch();}}>刷新登录状态</button>}
  </>;
  if (unsupported(status.error) && (recovery || windowUnknown)) return <>
    {!openingWindow&&<p role="status">{windowUnknown?'本人登录状态待确认':'尚未连接'}</p>}{recovery}
    {!openingWindow&&refreshWindow&&<button type="button" onClick={refreshWindow}>刷新登录状态</button>}
  </>;
  if (unsupported(status.error)) return <p>{collection === undefined ? '个人扫码当前不可用。' :
    collection ? '个人小红书连接尚未启用，当前无法扫码。' : '工作台采集未启用。'}</p>;
  const errorMessage = status.error instanceof ApiError && status.error.status === 429
    ? '登录检查过于频繁，稍后再试。' : '暂时无法确认本人登录状态。';
  const waiting = status.isFetching && probeBusy(status.failureReason);
  const failedInitialCheck = status.isError && !status.data;
  let statusMessage = '正在检查本人登录状态…';
  if (waiting) statusMessage = code ? '正在等待上一轮检查完成…' : '上一轮检查仍在进行，稍后会自动更新登录状态。';
  else if (failedInitialCheck && probeBusy(status.error)) statusMessage = '登录检查仍未完成。你可以再检查一次。';
  else if (status.isError) statusMessage = errorMessage;
  else if (logged) statusMessage = '本人已登录';
  else if (windowUnknown) statusMessage = '本人登录状态待确认';
  else if (status.data) statusMessage = status.data.status === 'not_logged_in' ? '本人未登录' : '本人登录状态待确认';

  // Status uses its own request. Once collection is available, it need not block an explicit get-code click.
  const canIssue = !logged && !(recovery && status.isPending) && (collection === true || status.data?.status === 'not_logged_in');
  return <><p role="status">{statusMessage}</p>
    {canIssue && !openingWindow && <button type="button" disabled={issue.isPending}
      onClick={() => {
        if (issuing.current) return;
        issuing.current = true;
        setExpired(true);
        issue.mutate(code?.qr_id);
      }}>{code ? (expired ? '获取新二维码' : '更换二维码') : '获取小红书二维码'}</button>}
    {!logged && !issue.isPending && (!code || issue.isError || expired) && recovery}
    {issue.isPending && !logged && <p role="status">正在获取小红书登录二维码…</p>}
    {code && !logged && !issue.isPending && !issue.isError && (expired ? <p>当前二维码已失效。</p> :
      <><img className="platform-qr" alt="小红书登录二维码" src={'data:image/png;base64,' + code.image} />
        <p>请用小红书扫码。确认后，窗口会自动检查登录状态。</p></>)}
    {issue.isError && !logged && <p role="alert">{issue.error instanceof ApiError && issue.error.code === 'LOGIN_QR_STALE'
      ? requestErrorMessage(issue.error) : '取码未完成，请重试。'}</p>}
    {!openingWindow && (!code || expired) && (status.data || failedInitialCheck) && <button type="button" disabled={status.isFetching || issue.isPending}
      onClick={() => {refreshWindow?.();void status.refetch();}}>{failedInitialCheck ? '重新检查小红书' : '刷新登录状态'}</button>}
  </>;
}
