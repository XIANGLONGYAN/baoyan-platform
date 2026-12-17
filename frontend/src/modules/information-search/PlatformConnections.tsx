import { createPortal } from 'react-dom';
import { useLayoutEffect, useRef, useState } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import { skipToken, useQuery } from '@tanstack/react-query';
import type { components } from './api.generated';
import { Dialog } from '../../shared/Dialog';
import { request } from '../../shared/http';
import { useAuth } from '../accounts/AuthProvider';
import FollowPanel, { fetchPersonalWechat, personalWechatKey } from './FollowPanel';
import ZhihuLogin, { useZhihuLogin } from './ZhihuLogin';
import PersonalLogin from './PersonalLogin';
import { localXhsLogin, useXhsWindow } from './useXhsWindow';
import './platform-connections.css';

type LoginWindow = {xhs_local_login?:boolean; xhs_local_only?:boolean; xhs_window_confirmed?:boolean; xhs_window_open?:boolean};
function confirmedWindow(state?:LoginWindow) {
  // Window and QR logins are checked independently. A closed window must
  // defer to the personal status endpoint, not imply a QR logout.
  return state?.xhs_local_login===true && state.xhs_window_confirmed===true && state.xhs_window_open!==false;
}

function useStatus<T extends LoginWindow>(key: readonly string[], path: string, opening: {current:boolean}) {
  return useQuery<T>({queryKey:key, retry:false, gcTime:0,
    // A navigation or a transient error can interrupt confirmation while the
    // window remains open. Do not compete with the active login poll.
    refetchInterval:({state})=>{
      if(opening.current || state.fetchStatus!=='idle')return false;
      const bridge=state.data;
      if(!bridge)return state.status==='error' && state.errorUpdateCount<=2 ? 12000 : false;
      if(!bridge.xhs_local_login || !(bridge.xhs_window_open || confirmedWindow(bridge)))return false;
      return state.status==='error' ? 12000 : 5000;
    },
    queryFn: ({signal}) => request<T>(path,{signal:AbortSignal.any([signal,AbortSignal.timeout(10000)])})});
}

function Contents({owner,zhihu}: {owner:string;zhihu:ReturnType<typeof useZhihuLogin>}) {
  const [params] = useSearchParams();
  // Only describe the selected round. Search evidence never authenticates a user.
  const round = useQuery<components['schemas']['TurnView']>({
    queryKey:['search-workflow',owner,params.get('task'),params.get('turn'),0],
    queryFn:skipToken,
  });
  const hasXhsResult = round.data?.diandian_reports?.some(report =>
    report.status === 'ready' && report.references?.length);
  const opening=useRef(false);
  const capability = useStatus<LoginWindow & {zhihu_search_configured:boolean; zhihu_public_links?:boolean; xhs_collection_enabled:boolean}>(['platform-capabilities',owner],'/information-search/platform-capabilities',opening);
  const localLogin = useXhsWindow(owner, capability.data?.xhs_local_login ? localXhsLogin : undefined, ()=>void capability.refetch());
  const waiting=localLogin.waiting||localLogin.authorize.isPending;
  useLayoutEffect(()=>{opening.current=waiting;},[waiting]);
  const unknown=capability.isError||capability.fetchStatus==='paused';
  const follows = useQuery({ queryKey: personalWechatKey, queryFn: fetchPersonalWechat, retry: false });
  const [section,setSection] = useState<'wechat' | null>(null);
  return <div className="platform-list">
    <section><h3>小红书</h3>
      {hasXhsResult && <small>本轮已取得小红书来源</small>}
      {!unknown && capability.isSuccess && confirmedWindow(capability.data) && !capability.data.xhs_local_only
        ? <>
            <p role="status">本人已登录</p>
            <p>关闭小红书登录窗口后，工作台就能在后台定时查新。</p>
            <button type="button" disabled={capability.isFetching} onClick={()=>void capability.refetch()}>刷新登录状态</button>
          </>
        : <PersonalLogin owner={owner} collection={capability.data?.xhs_collection_enabled}
            localStatus={capability.data?.xhs_local_only ? {
              confirmed: !unknown && confirmedWindow(capability.data),
              open: capability.data.xhs_window_open,
              closedAfterRefresh: async () => {
                const result = await capability.refetch({cancelRefetch:false});
                return result.isSuccess && result.data.xhs_local_only === true && result.data.xhs_window_open === false;
              },
            } : undefined}
            openingWindow={waiting} windowUnknown={unknown&&capability.data?.xhs_local_login!==false}
            refreshWindow={unknown||capability.data?.xhs_local_login
              ? ()=>void capability.refetch({cancelRefetch:false}) : undefined}
            recovery={capability.data?.xhs_local_login && <>
              <button type="button" disabled={localLogin.authorize.isPending||localLogin.waiting}
                aria-label="打开小红书登录窗口" onClick={()=>localLogin.authorize.mutate()}>
                {localLogin.authorize.isPending?'正在打开登录窗口…':'打开小红书登录窗口'}
              </button>
              {localLogin.waiting&&<p role="status">等待本人确认…</p>}
              {localLogin.notice&&<p role="status">{localLogin.notice}</p>}
              {localLogin.authorize.isError&&<p role="alert">暂时无法打开登录窗口。请先检查已打开的小红书窗口，再刷新登录状态。</p>}
            </>} />}
    </section>
    <section className="platform-wechat"><h3>微信</h3>
      {section !== 'wechat' && <p>{follows.data ? '已关注公众号来源 ' + follows.data.length + ' 个' : follows.isError ? '公众号关注状态暂不可用' : '正在读取关注来源…'}</p>}
      <button type="button" aria-expanded={section === 'wechat'} onClick={() => setSection(section === 'wechat' ? null : 'wechat')}>管理公众号关注</button>
      {section === 'wechat' && <FollowPanel discovery="" candidates={[]} embedded wechatOnly connectionOnly />}</section>
    <section><h3>知乎</h3>
      {capability.data && <small>{capability.data.zhihu_search_configured ? '公开检索已配置' :
        capability.data.zhihu_public_links ? '可搜索公开链接' : '公开检索未配置'}</small>}
      <ZhihuLogin {...zhihu} />
    </section>
  </div>;
}

type GuideProps = { guideHost: HTMLDivElement | null };

export default function PlatformConnections({guideHost}: GuideProps) {
  const owner = useAuth().user?.id;
  return owner ? <OwnerConnections key={owner} owner={owner} guideHost={guideHost} /> : null;
}

function OwnerConnections({owner, guideHost}: GuideProps & {owner: string}) {
  const {pathname} = useLocation();
  const pref = 'baoyan.platform-guide.' + owner;
  const [dismissed,setDismissed] = useState(() => {try {return localStorage.getItem(pref) === '1';} catch {return false;}});
  const [open,setOpen] = useState(false);
  function dismiss() {setDismissed(true); try {localStorage.setItem(pref,'1');} catch { /* Session dismissal still applies. */ }}
  const [params] = useSearchParams();
  // Keep only a user-started Zhihu check alive while the dialog is hidden.
  // The keyed owner boundary tears it down immediately at sign-out or switch.
  const zhihu = useZhihuLogin(owner, open);
  const guide = !dismissed && !params.has('task') && ['/research','/research/unified'].includes(pathname);
  return <div className="platform-entry">
    <button type="button" className="platform-trigger" onClick={() => {if (guide) dismiss(); setOpen(true);}}>平台连接</button>
    {guide && guideHost && createPortal(<aside className="platform-guide" aria-label="首次检索提示">
      <span>登录和关注都在「平台连接」</span>
      <button type="button" onClick={dismiss}>知道了</button>
    </aside>, guideHost)}
    <Dialog open={open} title="平台连接" onClose={() => setOpen(false)}>
      {open && <Contents owner={owner} zhihu={zhihu} />}
    </Dialog>
  </div>;
}
