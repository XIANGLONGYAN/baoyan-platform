import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { request } from '../../shared/http';

type Status = 'logged_in' | 'not_logged_in' | 'unknown';
type PersonalStatus = {status: Status; confirmed?: boolean; updated_at?: number | null};

const signin = 'https://www.zhihu.com/signin';

export function useZhihuReader(owner: string, open: boolean) {
  const [readerReady, setReaderReady] = useState<boolean | null>(null);
  useEffect(() => {
    if (!open) return;
    let dispose = () => {};
    function probe(background = false) {
      dispose();
      if (!background) setReaderReady(null);
      const requestId = crypto.randomUUID();
      const {port1, port2} = new MessageChannel();
      const timer = window.setTimeout(() => {
        port1.close();
        setReaderReady(false);
      }, 2500);
      dispose = () => { clearTimeout(timer); port1.close(); };
      port1.onmessage = ({data}) => {
        if (data?.requestId !== requestId) return;
        setReaderReady(data.status === 'ready' && data.zhihuStatus === true);
        dispose();
      };
      window.postMessage({channel:'yanlu-local-reader-v2', action:'ping', requestId, userId:owner}, location.origin, [port2]);
    }
    probe();
    // A different workbench tab may have paired while this one was hidden.
    const visible = () => { if (!document.hidden) probe(true); };
    const connected = () => probe();
    document.addEventListener('visibilitychange', visible);
    window.addEventListener('yanlu-reader-connected', connected);
    return () => {
      dispose();
      document.removeEventListener('visibilitychange', visible);
      window.removeEventListener('yanlu-reader-connected', connected);
    };
  }, [owner, open]);

  return readerReady;
}

export default function ZhihuLogin({owner}: {owner: string}) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const status = useQuery<PersonalStatus>({
    queryKey: ['zhihu-personal-status', owner],
    queryFn: ({signal}) => request<PersonalStatus>('/information-search/zhihu-personal-status', {
      expectedUser: owner, signal: AbortSignal.timeout(10000),
    }),
    gcTime: 0, retry: false,
  });
  const save = useMutation({
    mutationFn: (next: 'logged_in' | 'not_logged_in') => request<PersonalStatus>('/information-search/zhihu-personal-status', {
      method: 'PUT', expectedUser: owner,
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({status: next}),
      signal: AbortSignal.timeout(10000),
    }),
    onSuccess: data => {
      queryClient.setQueryData(['zhihu-personal-status', owner], data);
      setConfirming(false);
    },
  });
  const current = status.data?.status;
  const message = status.isPending ? '正在读取知乎登录状态…'
    : status.isError ? '暂时无法读取知乎登录状态。'
    : current === 'logged_in' ? '本人已登录'
    : current === 'not_logged_in' ? '本人未登录'
    : '尚未确认知乎登录状态';
  return <>
    <p role="status">{message}</p>
    {status.data?.confirmed && <small>本人确认</small>}
    <a className="button button--secondary" href={signin} target="_blank" rel="noreferrer"
      onClick={() => { save.reset(); setConfirming(true); }}>登录知乎</a>
    {confirming && <div role="dialog" aria-label="确认知乎登录状态" className="zhihu-confirm">
      <p>请确认你在知乎官网的登录状态</p>
      <div className="zhihu-confirm-actions">
        <button type="button" className="button button--primary" disabled={save.isPending}
          onClick={() => save.mutate('logged_in')}>已登录</button>
        <button type="button" className="button button--secondary" disabled={save.isPending}
          onClick={() => save.mutate('not_logged_in')}>未登录</button>
      </div>
      <a href={signin} target="_blank" rel="noreferrer">重新打开知乎官网</a>
      {save.isError && <p role="alert">保存失败，请重试。</p>}
    </div>}
  </>;
}
