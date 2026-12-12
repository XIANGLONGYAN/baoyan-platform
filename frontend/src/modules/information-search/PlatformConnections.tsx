import { useState } from 'react';
import { createPortal } from 'react-dom';
import { useLocation } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { request } from '../../shared/http';
import { useAuth } from '../accounts/AuthProvider';
import FollowPanel, { sourceFollowsKey } from './FollowPanel';
import PersonalLogin from './PersonalLogin';
import './platform-connections.css';

function useStatus<T>(key: readonly string[], path: string) {
  return useQuery({queryKey:key, retry:false, gcTime:0,
    queryFn: ({signal}) => request<T>(path,{signal})});
}

function Contents({owner}: {owner:string}) {
  const capability = useStatus<{zhihu_search_configured:boolean; xhs_collection_enabled:boolean}>(['platform-capabilities',owner],'/information-search/platform-capabilities');
  const follows = useStatus<{follows:{platform:string}[]}>(sourceFollowsKey,'/information-search/follows');
  const [section,setSection] = useState<'wechat' | null>(null);
  return <div className="platform-list">
    <section><h3>小红书</h3><PersonalLogin owner={owner} collection={capability.data?.xhs_collection_enabled} /></section>
    <section><h3>微信</h3>
      <p>{follows.data ? '已关注公众号来源 ' + follows.data.follows.filter(f => f.platform === 'wechat').length + ' 个' : follows.isError ? '公众号关注状态暂不可用' : '正在读取关注来源…'}</p>
      <button type="button" aria-expanded={section === 'wechat'} onClick={() => setSection(section === 'wechat' ? null : 'wechat')}>管理公众号关注</button>
      {section === 'wechat' && <FollowPanel discovery="" candidates={[]} initialOpen wechatOnly />}</section>
    <section><h3>知乎</h3>
      <a className="button button--secondary" href="https://www.zhihu.com/signin" target="_blank" rel="noreferrer">登录知乎</a>
    </section>
  </div>;
}

export default function PlatformConnections({guideHost}: {guideHost: HTMLDivElement | null}) {
  const auth = useAuth();
  const {pathname} = useLocation();
  const owner = auth.user?.id;
  const pref = 'baoyan.platform-guide.' + owner;
  const [dismissed,setDismissed] = useState(() => {try {return localStorage.getItem(pref) === '1';} catch {return false;}});
  const [open,setOpen] = useState(false);
  function dismiss() {setDismissed(true); try {localStorage.setItem(pref,'1');} catch { /* Session dismissal still applies. */ }}
  if (!owner) return null;
  const guide = !dismissed && ['/research','/research/unified'].includes(pathname);
  return <div className="platform-entry">
    <button type="button" className="platform-trigger" onClick={() => {if (guide) dismiss(); setOpen(true);}}>平台连接</button>
    {guide && guideHost && createPortal(<aside className="platform-guide" aria-label="首次检索提示"><span>小红书、公众号和知乎的连接可在「平台连接」管理。</span><button type="button" onClick={dismiss}>知道了</button></aside>, guideHost)}
    <Dialog open={open} title="平台连接" onClose={() => setOpen(false)}>
      {open && <Contents owner={owner} />}
    </Dialog>
  </div>;
}
