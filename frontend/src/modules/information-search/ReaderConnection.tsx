import { useEffect, useState } from 'react';

type State = 'checking' | 'ready' | 'unpaired' | 'unavailable';

export default function ReaderConnection({ owner }: { owner: string }) {
  const [state, setState] = useState<State>('checking');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    const requestId = crypto.randomUUID();
    const { port1, port2 } = new MessageChannel();
    setState('checking');
    function finish(next: State) {
      if (!active) return;
      setState(next);
      active = false;
      clearTimeout(timer);
      port1.close();
    }
    const timer = window.setTimeout(() => {
      port1.postMessage({ action: 'cancel' });
      finish('unavailable');
    }, 6000);
    port1.onmessage = ({ data }) => {
      if (data?.requestId !== requestId) return;
      finish(data.status === 'ready' ? 'ready' : data.status === 'unpaired' ? 'unpaired' : 'unavailable');
    };
    const reconnect = () => setAttempt(value => value + 1);
    window.addEventListener('yanlu-reader-connected', reconnect);
    window.postMessage({ channel: 'yanlu-local-reader-v2', action: 'ping', userId: owner, requestId },
      location.origin, [port2]);
    return () => {
      active = false;
      clearTimeout(timer);
      port1.postMessage({ action: 'cancel' });
      port1.close();
      window.removeEventListener('yanlu-reader-connected', reconnect);
    };
  }, [owner, attempt]);
  return <div>
    <p role="status">{state === 'checking' ? '正在检查本机阅读器…' : state === 'ready'
      ? '本机阅读器已连接当前工作台账号。' : state === 'unpaired'
        ? '本机阅读器尚未绑定当前工作台账号，请点击浏览器工具栏中的阅读器图标绑定。'
        : '未检测到可用的本机阅读器，请安装或重新加载后再检查。'}</p>
    <button type="button" disabled={state === 'checking'} onClick={() => setAttempt(value => value + 1)}>检查本机阅读器</button>
    <p>阅读器连接状态不代表知乎登录状态，请在知乎页面确认本人登录。</p>
  </div>;
}
