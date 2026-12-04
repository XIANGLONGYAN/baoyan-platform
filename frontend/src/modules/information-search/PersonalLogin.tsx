import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ApiError, errorMessage as requestErrorMessage, request } from '../../shared/http';

type Login = {status: 'logged_in' | 'not_logged_in' | 'unknown'};
type Code = {qr_id: string; image: string; expires_at: number};
type QrResponse = Code | {qr_id: null; image: null; expires_at: null};
const endpoint = '/xhs/connection';
const pollInterval = 3000;
const failureBackoff = 8000;
const maximumQrWait = 240000;
// The server's QR request has a 35-second bound. Allow transport overhead too.
const qrRequestTimeout = 45000;
function probeBusy(error: unknown) {
  return error instanceof ApiError && error.status === 429 && error.code === 'LOGIN_PROBE_BUSY';
}
function unsupported(error: unknown) {
  return error instanceof ApiError && (error.status === 404 || error.code === 'PERSONAL_SESSIONS_UNAVAILABLE');
}

export default function PersonalLogin({ owner, collection }: {owner: string; collection?: boolean}) {
  return <OwnerLogin key={owner} owner={owner} collection={collection} />;
}

function OwnerLogin({ owner, collection }: {owner: string; collection?: boolean}) {
  const [code, setCode] = useState<(Code & { deadline: number }) | null>(null);
  const [expired, setExpired] = useState(false);
  const qrRequest = useRef<AbortController | null>(null);
  const issuing = useRef(false);
  useEffect(() => () => { qrRequest.current?.abort(); }, []);
  const status = useQuery({queryKey: ['personal-xhs-status', owner], gcTime: 0,
    retry: (failures, error) => probeBusy(error) && failures < 2,
    retryDelay: failureBackoff,
    networkMode: 'always',
    refetchOnWindowFocus: false,
    queryFn: ({signal}) => request<Login>(endpoint + '/status', {
      method: 'POST', signal: AbortSignal.any([signal, AbortSignal.timeout(14000)]),
    }),
    refetchInterval: ({state}) => {
      if (!code || expired || state.fetchStatus !== 'idle' || unsupported(state.error) || state.data?.status === 'logged_in') {
        return false;
      }
      const delay = state.status === 'error' ? failureBackoff : pollInterval;
      return Date.now() + delay < code.deadline ? delay : false;
    },
  });
  useEffect(() => {
    if (!code) return;
    const timeout = window.setTimeout(() => setExpired(true), Math.max(0, code.deadline - Date.now()));
    return () => clearTimeout(timeout);
  }, [code]);
  const issue = useMutation({
    networkMode: 'always',
    onSettled: () => { issuing.current = false; },
    mutationFn: async (previous: string | undefined) => {
      qrRequest.current?.abort();
      const controller = new AbortController();
      qrRequest.current = controller;
      const next = await request<QrResponse>(endpoint + '/qr' +
        (previous ? '?' + new URLSearchParams({replace_qr:previous}) : ''), {
        method:'POST', expectedUser: owner,
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(qrRequestTimeout)]),
      });
      return {next, controller};
    },
    onSuccess: ({next, controller}) => {
      if (controller.signal.aborted || qrRequest.current !== controller) return;
      const now = Date.now();
      const deadline = next.image ? Math.min(next.expires_at * 1000, now + maximumQrWait) : now;
      setCode(next.image ? {...next, deadline} : null);
      setExpired(deadline <= now);
      if (!next.image) void status.refetch();
    },
  });
  const logged = status.isSuccess && status.data.status === 'logged_in';
  useEffect(() => { if (logged) setCode(null); }, [logged]);
  if (unsupported(status.error)) return <p>{collection === undefined ? '个人扫码当前不可用。' :
    collection ? '个人小红书连接尚未启用，当前无法扫码。' : '工作台采集未启用。'}</p>;
  const errorMessage = status.error instanceof ApiError && status.error.status === 429
    ? '登录检查过于频繁，稍后再试。' : '暂时无法确认本人登录状态。';
  const waiting = status.isFetching && probeBusy(status.failureReason);
  if (waiting && !code) return <p role="status">上一轮检查仍在进行，稍后会自动更新登录状态。</p>;
  if (status.isError && !status.data) return <><p>{probeBusy(status.error) ? '登录检查仍未完成。你可以再检查一次。' : errorMessage}</p>
    <button type="button" disabled={status.isFetching} onClick={() => void status.refetch()}>重新检查小红书</button></>;
  if (!status.data) return <p>正在检查本人登录状态…</p>;
  return <><p role="status">{waiting ? '正在等待上一轮检查完成…' : status.isError ? errorMessage : logged ? '本人已登录' : status.data.status === 'not_logged_in' ? '本人未登录' : '本人登录状态待确认'}</p>
    {!logged && <button type="button" disabled={issue.isPending || status.isFetching}
      onClick={() => {
        if (issuing.current) return;
        issuing.current = true;
        setExpired(true);
        issue.mutate(code?.qr_id);
      }}>{code ? (expired ? '获取新二维码' : '更换二维码') : '获取小红书二维码'}</button>}
    {issue.isPending && !logged && <p role="status">正在获取小红书登录二维码…</p>}
    {code && !logged && !issue.isPending && !issue.isError && (expired ? <p>当前二维码已失效。</p> :
      <><img className="platform-qr" alt="小红书登录二维码" src={'data:image/png;base64,' + code.image} />
        <p>请用小红书扫码。确认后，窗口会自动检查登录状态。</p></>)}
    {issue.isError && !logged && <p role="alert">{issue.error instanceof ApiError && issue.error.code === 'LOGIN_QR_STALE'
      ? requestErrorMessage(issue.error) : '取码未完成，请重试。'}</p>}
    {(!code || expired) && <button type="button" disabled={status.isFetching || issue.isPending}
      onClick={() => void status.refetch()}>刷新登录状态</button>}
  </>;
}
