import { useEffect, useRef, useState, type MouseEvent } from 'react';

type Status = 'idle' | 'checking' | 'logged_in' | 'not_logged_in' | 'unknown' | 'unavailable';

const signin = 'https://www.zhihu.com/signin';

export function useZhihuLogin(owner: string, open: boolean) {
  const [status, setStatus] = useState<Status>('idle');
  const [readerReady, setReaderReady] = useState<boolean | null>(null);
  const queued = useRef(false);
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => () => { stop.current?.(); }, [owner]);
  useEffect(() => {
    if (!open) return;
    let dispose = () => {};
    function probe() {
      dispose();
      setReaderReady(null);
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
    window.addEventListener('yanlu-reader-connected', probe);
    return () => {
      if (queued.current) {
        queued.current = false;
        setStatus('idle');
      }
      dispose();
      window.removeEventListener('yanlu-reader-connected', probe);
    };
  }, [owner, open]);

  useEffect(() => {
    if (!open || readerReady === null) return;
    if (queued.current) {
      queued.current = false;
      if (readerReady) check();
      else {
        // A click during the initial handshake already prevented native
        // navigation. Keep the direct link usable even without a reader.
        stop.current?.();
        setStatus('unavailable');
        window.open(signin, '_blank', 'noopener,noreferrer');
      }
    } else if (readerReady) {
      setStatus(current => current === 'unavailable' ? 'idle' : current);
    } else if (stop.current) {
      stop.current();
      setStatus('unavailable');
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
      if (next === 'unavailable') setReaderReady(false);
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
    port1.onmessage = ({data}) => {
      if (stop.current !== cancel || data?.requestId !== requestId) return;
      if (data.status === 'zhihu-done') return finish('unknown');
      if (data.status !== 'zhihu-state') return finish('unavailable');
      clearTimeout(deadline);
      setStatus(data.state === 'logged_in' || data.state === 'not_logged_in' ? data.state : 'unknown');
    };
    window.postMessage({channel:'yanlu-local-reader-v2', action:'zhihu-status', requestId, userId:owner}, location.origin, [port2]);
  }

  function login(event: MouseEvent<HTMLAnchorElement>) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (readerReady === null) {
      event.preventDefault();
      queued.current = true;
      setStatus('checking');
    } else if (readerReady) {
      event.preventDefault();
      if (status !== 'checking') check();
    } else {
      setStatus('unavailable');
    }
  }
  return {status,login};
}

export default function ZhihuLogin({status,login}:ReturnType<typeof useZhihuLogin>) {
  return <>
    <p role="status">{{
      idle:'登录状态待确认',
      checking:'正在检查知乎登录状态…',
      logged_in:'本人已登录',
      not_logged_in:'本人未登录，请在知乎页面完成登录。',
      unknown:'暂时无法确认本人登录状态。',
      unavailable:'知乎状态同步需要绑定本机阅读器。',
    }[status]}</p>
    <a className="button button--secondary" href={signin} target="_blank" rel="noreferrer" onClick={login}>
      {status === 'logged_in' ? '打开知乎' : '登录知乎'}
    </a>
    {status === 'unavailable' && <p><a href="/assets/local-article-reader.zip" download>下载本机阅读器</a>，加载扩展后在工作台点击阅读器图标绑定。</p>}
  </>;
}
