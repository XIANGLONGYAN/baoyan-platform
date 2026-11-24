import { useState } from 'react';
import { useLocation } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { request } from '../../shared/http';
import { useAuth } from '../accounts/AuthProvider';
import QQConnections, { qqConnectionsKey } from '../information-library/QQConnections';
import FollowPanel, { sourceFollowsKey } from './FollowPanel';
import PersonalLogin from './PersonalLogin';
import './platform-connections.css';

import { SourceAccountConnections } from '../source-accounts/SourceAccounts';

function useStatus<T>(key: readonly string[], path: string) {
  return useQuery({queryKey:key, retry:false, gcTime:0,
    queryFn: ({signal}) => request<T>(path,{signal})});
}

function Contents({owner}: {owner:string}) {
  const capability = useStatus<{zhihu_search_configured:boolean; xhs_collection_enabled:boolean}>(['platform-capabilities',owner],'/information-search/platform-capabilities');
  const groups = useStatus<{groups:{state:string}[]}>(qqConnectionsKey,'/information-messages/qq/connections');
  const follows = useStatus<{follows:{platform:string}[]}>(sourceFollowsKey,'/information-search/follows');
  const [section,setSection] = useState<'wechat' | 'qq' | null>(null);
  return <div className="platform-list">
    <section><h3>小红书</h3><PersonalLogin owner={owner} collection={capability.data?.xhs_collection_enabled} /></section>
    <section><h3>微信</h3><SourceAccountConnections provider="wechat" inDialog />
      <p>{follows.data ? '已关注公众号来源 ' + follows.data.follows.filter(f => f.platform === 'wechat').length + ' 个' : follows.isError ? '公众号关注状态暂不可用' : '正在读取关注来源…'}</p>
      <button type="button" aria-expanded={section === 'wechat'} onClick={() => setSection(section === 'wechat' ? null : 'wechat')}>管理来源关注</button>
      {section === 'wechat' && <FollowPanel discovery="" candidates={[]} initialOpen />}</section>
    <section><h3>QQ</h3><SourceAccountConnections provider="qq" inDialog />
      <p>{groups.data ? '已绑定并启用的群 ' + groups.data.groups.filter(g => g.state === 'active').length + ' 个' : groups.isError ? '群连接状态暂不可用' : '正在读取群连接…'}</p>
      <button type="button" aria-expanded={section === 'qq'} onClick={() => setSection(section === 'qq' ? null : 'qq')}>管理 QQ 群连接</button>
      {section === 'qq' && <QQConnections />}</section>
    <section><h3>知乎</h3><p>{capability.data ? capability.data.zhihu_search_configured ? '工作台公开检索凭据已配置' : '工作台公开检索凭据未配置' : capability.isError ? '暂时无法读取检索配置' : '正在读取检索配置…'}</p>
      <p>遇到受限文章，可从检索结果打开知乎原文，在知乎确认本人登录。</p></section>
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
    {guide && <aside className="platform-guide" aria-label="首次检索提示"><span>在「平台连接」查看各来源的授权和关注状态。</span><button type="button" onClick={dismiss}>知道了</button></aside>}
    <Dialog open={open} title="平台连接" onClose={() => setOpen(false)}>
      {open && <Contents owner={owner} />}
    </Dialog>
  </div>;
}
