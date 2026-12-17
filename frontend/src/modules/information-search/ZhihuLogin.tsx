import { useEffect, useRef, useState, type MouseEvent } from 'react';

type Status = 'idle' | 'checking' | 'logged_in' | 'not_logged_in' | 'unknown' | 'unavailable' | 'last_check';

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

export function useZhihuLogin(owner: string, open: boolean) {
  const readerReady = useZhihuReader(owner, open);
  const [status, setStatus] = useState<Status>('idle');
  const [lastCheck, setLastCheck] = useState('');
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => {
    setLastCheck('');
    setStatus('idle');
    return () => { stop.current?.(); };
  }, [owner]);

  useEffect(() => {
    if (!open || readerReady === null) return;
    if (readerReady) {
      setStatus(current => current === 'unavailable' ? 'idle' : current);
    } else {
      stop.current?.();
      setLastCheck('');
      setStatus(current => current === 'idle' ? 'idle' : 'unavailable');
    }
  }, [open, readerReady]);

  function check() {
    stop.current?.();
    const requestId = crypto.randomUUID();
    const {port1, port2} = new MessageChannel();
    const deadline = window.setTimeout(() => finish('unavailable'), 6000);
    const expiry = window.setTimeout(() => finish('unknown'), 5 * 60 * 1000 + 1000);
    function finish(next: Status) {
      if (stop.current !== cancel) return;
      cancel();
      setStatus(next);
    }
    function cancel() {
      stop.current = null;
      clearTimeout(deadline);
      clearTimeout(expiry);
      port1.postMessage({action:'cancel'});
      port1.close();
    }
    stop.current = cancel;
    setStatus('checking');
    let confirmed = '';
    port1.onmessage = ({data}) => {
      if (stop.current !== cancel || data?.requestId !== requestId) return;
      if (data.status === 'zhihu-done') {
        setLastCheck(confirmed);
        return finish(confirmed ? 'last_check' : 'unknown');
      }
      if (data.status !== 'zhihu-state') return finish('unavailable');
      clearTimeout(deadline);
      confirmed = data.state === 'logged_in' || data.state === 'not_logged_in'
        ? new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false}) +
          (data.state === 'logged_in' ? ' 确认已登录' : ' 确认未登录') : '';
      setStatus(data.state === 'logged_in' || data.state === 'not_logged_in' ? data.state : 'unknown');
    };
    window.postMessage({channel:'yanlu-local-reader-v2', action:'zhihu-status', requestId, userId:owner}, location.origin, [port2]);
  }

  function login(event: MouseEvent<HTMLAnchorElement>) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    // Native navigation stays available during detection and after a failed check.
    if (!readerReady || status === 'unavailable') return;
    event.preventDefault();
    if (status !== 'checking') check();
  }
  return {status,login,readerReady,lastCheck};
}

export default function ZhihuLogin({status,login,readerReady,lastCheck}:ReturnType<typeof useZhihuLogin>) {
  return <>
    <p role="status">{{
      idle:readerReady ? '可检查本人登录状态' : '在知乎查看原文，登录状态以知乎页面为准。',
      checking:'正在检查知乎登录状态…',
      logged_in:'本人已登录',
      last_check:'上次检查 · ' + lastCheck,
      not_logged_in:'本人未登录，请在知乎页面完成登录。',
      unknown:'暂时无法确认本人登录状态。',
      unavailable:'请在知乎页面确认登录状态。',
    }[status]}</p>
    <a className="button button--secondary" href={signin} target="_blank" rel="noreferrer" onClick={login}>
      {status === 'last_check' ? '重新检查知乎' : status === 'logged_in' ? '打开知乎' : '登录知乎'}
    </a>
  </>;
}
