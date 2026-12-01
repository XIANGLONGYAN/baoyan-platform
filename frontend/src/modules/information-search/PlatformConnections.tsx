import { useState } from 'react';
import { Link, useLocation } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { request } from '../../shared/http';
import { useAuth } from '../accounts/AuthProvider';
import FollowPanel, { sourceFollowsKey } from './FollowPanel';
import PersonalLogin from './PersonalLogin';
import ReaderConnection from './ReaderConnection';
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
    <section><h3>知乎</h3><p>{capability.data ? capability.data.zhihu_search_configured ? '工作台公开检索凭据已配置' : '工作台公开检索凭据未配置' : capability.isError ? '暂时无法读取检索配置' : '正在读取检索配置…'}</p>
      <p>在知乎完成本人登录后，可用同一个浏览器读取本人可见的文章。</p>
      <ReaderConnection key={owner} owner={owner} />
      <p><a href="https://www.zhihu.com/signin" target="_blank" rel="noreferrer">前往知乎登录</a>
        {' · '}<Link to="/research/library">打开收藏夹继续阅读</Link></p>
      <details>
        <summary>登录后如何回到工作台继续阅读？</summary>
        <ol>
          <li>在知乎登录窗口完成登录，打开需要阅读的原文，确认正文可见。</li>
          <li>返回工作台收藏夹，打开同一篇收藏，使用本机阅读器补读。</li>
          <li>如果补读暂停并出现“已在官方页面确认可读，继续补读”，点击该按钮继续读取原收藏。</li>
        </ol>
        <p>桌面 Chrome 或 Edge 可<a href="/assets/local-article-reader.zip" download>下载本机阅读器</a>并解压，在扩展管理页开启开发者模式，加载已解压的扩展。返回已登录的工作台，点击阅读器图标绑定当前工作台账号。</p>
        <p>此处显示的是工作台公开搜索配置。本人知乎登录由知乎页面确认，搜索凭据配置后仍需实际检索才能确认可用。</p>
      </details></section>
  </div>;
}

export default function PlatformConnections() {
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
    {guide && <aside className="platform-guide" aria-label="首次检索提示"><span>在「平台连接」查看小红书登录、公众号关注和知乎检索状态。</span><button type="button" onClick={dismiss}>知道了</button></aside>}
    <Dialog open={open} title="平台连接" onClose={() => setOpen(false)}>
      {open && <Contents owner={owner} />}
    </Dialog>
  </div>;
}
