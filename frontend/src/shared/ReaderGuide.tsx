import { useEffect, useRef, useState } from 'react';

export default function ReaderGuide({login = false}: {login?: boolean}) {
  const guide = useRef<HTMLDetailsElement>(null);
  const connect = useRef<HTMLButtonElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const [pending, setPending] = useState(false);
  const [hint, setHint] = useState('');
  useEffect(() => {
    const button = connect.current;
    function closed() {
      clearTimeout(timer.current);
      setPending(false);
      setHint('未连接，随时可以再试。');
    }
    function finish(event: Event) {
      clearTimeout(timer.current);
      setPending(false);
      switch ((event as CustomEvent).detail) {
        case 'opened': setHint('请在新页面点“连接并返回工作台”。'); break;
        case 'ready': setHint('阅读器已连接。'); break;
        case 'different': setHint('已绑定其他账号。请换用自己的 Edge 配置文件。'); break;
        default: setHint('请在普通窗口登录工作台，刷新后再试。');
      }
    }
    button?.addEventListener('yanlu-reader-offer', finish);
    window.addEventListener('yanlu-reader-offer-closed', closed);
    return () => {
      clearTimeout(timer.current);
      button?.removeEventListener('yanlu-reader-offer', finish);
      window.removeEventListener('yanlu-reader-offer-closed', closed);
    };
  }, []);
  const [message, setMessage] = useState('');
  const [browser, setBrowser] = useState(navigator.userAgent.includes('Chrome/') && !navigator.userAgent.includes('Edg/') ? 'chrome' : 'edge');
  const storeId = browser === 'edge' ? import.meta.env.VITE_READER_EDGE_ID : import.meta.env.VITE_READER_CHROME_ID;
  const store = location.origin === 'https://yanluai.cn' && /^[a-p]{32}$/.test(storeId ?? '')
    ? (browser === 'edge' ? 'https://microsoftedge.microsoft.com/addons/detail/' : 'https://chromewebstore.google.com/detail/') + storeId : '';
  const url = browser + '://extensions/';
  const workbench = location.origin + '/research';
  async function copy(value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value);
      setMessage(label + '已复制，请粘贴到地址栏。');
    } catch {
      setMessage('请手动复制 ' + value);
    }
  }
  return <div style={{overflowWrap:'anywhere',lineHeight:1.65}}>
    {store ? <a className="button button--primary" href={store} target="_blank" rel="noreferrer"
      onClick={()=>{if(guide.current) guide.current.open=true;}}>前往{browser==='edge'?' Edge ':' Chrome '}安装阅读器</a>
      : <><a href="/assets/local-article-reader.zip"  download onClick={() => {
      if (guide.current) guide.current.open = true;
    }}>下载本机阅读器</a> <small>ZIP · 先解压，再选文件夹</small></>}
    <div>
      <button type="button" ref={connect} data-yanlu-connect-reader="" disabled={pending} onClick={()=>{
        setPending(true);
        setHint('');
        timer.current = window.setTimeout(() => {
          setPending(false);
          setHint('刚安装好？请再点一次连接。仍无回应时刷新此页，或从浏览器的“扩展”菜单打开阅读器。');
          if (guide.current) guide.current.open = true;
        }, 4000);
      }}>{pending ? '正在打开连接页…' : '连接已安装的阅读器'}</button>
      {hint && <p role="status">{hint}</p>}
    </div>
    <details ref={guide}>
      <summary style={{cursor:'pointer'}}>已下载？查看安装与绑定步骤</summary>
      <p>保留此页。安装后在新页面点<strong>“连接并返回工作台”</strong>。保存或打开缺正文的收藏时，阅读器可能自动补读，保存正文和链接。<a href="/assets/reader-privacy.html" target="_blank" rel="noreferrer">隐私说明</a></p>
      {!store && <p><strong>选择窗口里找不到 ZIP？</strong>这里仅显示文件夹。先取消选择，按下面第 1 步解压。</p>}
      <ol style={{paddingInlineStart:'1.4em'}}>
        {!store && <>
        <li>在下载时用的浏览器按 <kbd>Ctrl + J</kbd>，找到 <code>local-article-reader.zip</code>，点文件夹图标“在文件夹中显示”。右键压缩包 → <strong>全部解压缩</strong> → 解压。</li>
        <li>在 Edge 或 Chrome 新标签页打开扩展管理页。
          <div><select aria-label="选择安装阅读器的浏览器" value={browser}
            onChange={e => {setBrowser(e.target.value); setMessage('');}}>
            <option value="edge">Edge</option><option value="chrome">Chrome</option>
          </select> <code>{url}</code></div>
          <button type="button" onClick={() => void copy(url,'扩展管理地址')}>复制扩展管理地址</button>
        </li>
        <li>回到解压后的文件夹，看到 <code>manifest.json</code> 后，按 <kbd>Alt + D</kbd> 再按 <kbd>Ctrl + C</kbd> 复制文件夹路径。</li>
        <li>回到扩展管理页，开启“开发者模式”，点“加载解压缩的扩展”。在窗口底部<strong>“文件夹”框粘贴路径</strong>，点“选择文件夹”。安装后请保留该文件夹。</li>
        </>}
        <li>没看到连接页？在同一浏览器打开或刷新<strong>工作台标签页</strong>。点右上角<strong>拼图图标（扩展）</strong> → “研路 · 本机原文阅读器”。找不到拼图时，从右上角菜单打开“扩展”。
          <div><button type="button" onClick={() => void copy(workbench,'工作台地址')}>复制工作台地址</button></div>
        </li>
        <li>在连接页确认，图标出现 ✓ 即已绑定。{login ? '回到“平台连接”点击“登录知乎”检查状态。' : '如果补读未开始，重新打开对应收藏。'}</li>
      </ol>
      <div role="status">{message}</div>
    </details>
  </div>;
}
