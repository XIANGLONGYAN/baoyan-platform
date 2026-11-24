import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ApiError, request } from '../../shared/http';

type Login = {status: 'logged_in' | 'not_logged_in' | 'unknown'};
type Code = {qr_id: string; image: string; expires_at: number};
type QrResponse = Code | {qr_id: null; image: null; expires_at: null};
const endpoint = '/xhs/connection';
const pollInterval = 3000;
const initialBackoff = 8000;
const maximumQrWait = 240000;
function unsupported(error: unknown) {
  return error instanceof ApiError && (error.status === 404 || error.code === 'PERSONAL_SESSIONS_UNAVAILABLE');
}

export default function PersonalLogin({ owner, collection }: {owner: string; collection?: boolean}) {
  const [code, setCode] = useState<(Code & { deadline: number }) | null>(null);
  const [expired, setExpired] = useState(false);
  const status = useQuery({queryKey: ['personal-xhs-status', owner], retry: false, gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: ({signal}) => request<Login>(endpoint + '/status', {
      method: 'POST', signal: AbortSignal.any([signal, AbortSignal.timeout(14000)]),
    }),
    refetchInterval: ({state}) => {
      if (!code || expired || state.fetchStatus !== 'idle' || unsupported(state.error) || state.data?.status === 'logged_in') {
        return false;
      }
      const delay = state.fetchFailureCount ? Math.min(30000, initialBackoff * 2 ** (state.fetchFailureCount - 1)) : pollInterval;
      return Date.now() + delay < code.deadline ? delay : false;
    },
  });
  useEffect(() => {
    if (!code) return;
    const timeout = window.setTimeout(() => setExpired(true), Math.max(0, code.deadline - Date.now()));
    return () => clearTimeout(timeout);
  }, [code]);
  const issue = useMutation({
    mutationFn: (previous: string | undefined) => request<QrResponse>(endpoint + '/qr' +
      (previous ? '?' + new URLSearchParams({replace_qr:previous}) : ''), {method:'POST'}),
    onError: () => setCode(null),
    onSuccess: next => {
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
    collection ? '工作台采集已启用。需要授权时，请查看原采集任务的提示。' : '工作台采集未启用。'}</p>;
  const errorMessage = status.error instanceof ApiError && status.error.status === 429
    ? '登录检查过于频繁，稍后再试。' : '暂时无法确认本人登录状态。';
  if (status.isError && !status.data) return <><p>{errorMessage}</p>
    <button type="button" onClick={() => void status.refetch()}>重新检查小红书</button></>;
  if (!status.data) return <p>正在检查本人登录状态…</p>;
  return <><p>{status.isError ? errorMessage : logged ? '本人已登录' : status.data.status === 'not_logged_in' ? '本人未登录' : '本人登录状态待确认'}</p>
    {!logged && <button type="button" disabled={issue.isPending || status.isFetching}
      onClick={() => {setExpired(true); issue.mutate(code?.qr_id);}}>{code ? '更换二维码' : '获取小红书二维码'}</button>}
    {code && !logged && (expired ? <p>当前二维码已失效。</p> :
      <><img className="platform-qr" alt="小红书登录二维码" src={'data:image/png;base64,' + code.image} />
        <p>请用小红书扫码。确认后，窗口会自动检查登录状态。</p></>)}
    {issue.isError && <p role="alert">取码未完成，请重新检查登录状态。</p>}
    {(!code || expired) && <button type="button" disabled={status.isFetching || issue.isPending}
      onClick={() => void status.refetch()}>刷新登录状态</button>}
  </>;
}
