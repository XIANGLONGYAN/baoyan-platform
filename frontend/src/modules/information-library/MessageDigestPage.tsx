import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Building2, MessagesSquare } from 'lucide-react';
import { PageHead } from '../../shared/PageHead';
import { Dialog } from '../../shared/Dialog';
import { useAuth } from '../accounts/AuthProvider';
import FollowingPanel from '../notices/FollowingPanel';
import * as notices from '../notices/api';
import NoticesPage from '../notices/NoticesPage';
import LatestMessages from './LatestMessages';
import ScheduledFollowSettings from './ScheduledFollowSettings';
import MessagesPage from './MessagesPage';
import WechatSearch from './WechatSearch';
import FollowPanel, { fetchSourceFollows, sourceFollowsKey, fetchPersonalWechat, personalWechatKey } from '../information-search/FollowPanel';
import './message-digest.css';

export default function MessageDigestPage() {
  const { user } = useAuth();
  return <Digest key={user?.id} owner={user?.id ?? ''} />;
}

function Digest({ owner }: { owner: string }) {
  const { pathname, hash } = useLocation();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState(false);
  const [scheduling, setScheduling] = useState(false);
  const [noticeSettings, setNoticeSettings] = useState(false);
  const [addingWechat, setAddingWechat] = useState(false);
  const schoolDirty = useRef(false);
  const wechatDirty = useRef(false);
  const markSchoolDirty = useCallback((value: boolean) => { schoolDirty.current = value; }, []);
  const markWechatDirty = useCallback((value: boolean) => { wechatDirty.current = value; }, []);
  const [saving, setSaving] = useState(false);
  const setupSession = useRef(0);
  const schoolSubmit = useRef<(() => Promise<boolean>) | null>(null);
  const registerSchool = useCallback((submit: () => Promise<boolean>) => {
    schoolSubmit.current = submit;
  }, []);
  const accounts = useQuery({
    queryKey: personalWechatKey, queryFn: fetchPersonalWechat, retry:false,
  });
  const following = useQuery({ queryKey: ['notice-following'], queryFn: notices.following,
    refetchInterval: query => query.state.data?.running ? 5000 : 60000 });
  const management = params.get('tools') === 'notices' || params.has('q') || hash === '#following-title';
  const official = management || params.has('notice') || params.has('job') || params.get('digest') === 'official'
    || (pathname === '/notices' && !params.has('alert') && params.get('digest') !== 'messages');

  // Observe the same check when the connection dialog closes before its worker
  // finishes. A successful recheck can precede the next digest poll by a minute.
  const cache = useQueryClient();
  const tracking = useQuery({
    queryKey: sourceFollowsKey,
    queryFn: ({signal}) => fetchSourceFollows(signal, owner),
    enabled: query => !!owner && !official && !!query.state.data,
    staleTime: Infinity,
    refetchInterval: query => query.state.data?.follows.some(item =>
      item.platform === 'wechat' && item.verification?.rechecking && !item.error) ? 3000 : false,
  });
  const previous = useRef(tracking.data);
  useEffect(() => {
    const before = previous.current;
    previous.current = tracking.data;
    if (!before || official || !tracking.data) return;
    const received = tracking.data.follows.some(item => {
      if (item.platform !== 'wechat') return false;
      const old = before.follows.find(follow => follow.id === item.id);
      return old?.verification && item.evidence.some(article =>
        !old.evidence.some(saved => saved.url === article.url && saved.found === article.found));
    });
    if (!received) return;
    void cache.invalidateQueries({queryKey:['latest-messages', owner, 'wechat']});
    void cache.invalidateQueries({queryKey:['information-messages', 'wechat-inbox']});
    void cache.invalidateQueries({queryKey:['information-follows', 'personal-wechat', 'articles']});
  }, [cache, owner, official, tracking.data]);

  const showNoticeTools = official && (management || params.has('notice') || params.has('job'));
  const showMessageTools = !official && (params.has('alert') || hash === '#source-follows' || params.get('tools') === 'wechat');

  function openSetup() {
    setupSession.current += 1;
    schoolSubmit.current = null;
    schoolDirty.current = false;
    wechatDirty.current = false;
    setEditing(true);
  }

  function closeSetup() {
    setupSession.current += 1;
    setSaving(false);
    setEditing(false);
  }

  function select(tab: 'official' | 'messages') {
    const next = new URLSearchParams(params);
    next.set('digest', tab);
    for (const key of ['notice', 'job', 'alert', 'q', 'tools']) next.delete(key);
    setParams(next);
  }

  async function finishSetup() {
    if (!schoolSubmit.current) return;
    const session = setupSession.current;
    setSaving(true);
    try {
      if (await schoolSubmit.current() && setupSession.current === session) closeSetup();
    } finally {
      if (setupSession.current === session) setSaving(false);
    }
  }

  const count = (following.data?.targets?.length ?? 0) + (accounts.data?.length ?? 0);
  return <section className="message-digest" aria-labelledby="digest-title">
    <div className="digest-heading">
      <PageHead title={<span id="digest-title">消息速递</span>}
        description={count > 0 && following.isSuccess && accounts.isSuccess ? `已关注 ${count} 个院校和公众号来源` : undefined}
        actions={<>
          <button type="button" className="button button--secondary" onClick={() => setScheduling(true)}>关键词定时推送</button>
          {!official && <button type="button" className="button button--secondary" onClick={() => setAddingWechat(true)}>添加公众号</button>}
          <button type="button" className="button" onClick={openSetup}>＋ 管理关注</button>
        </>} />
    </div>
    {accounts.isError && !editing && !addingWechat && <p role="alert">
      公众号列表读取失败。<button type="button" disabled={accounts.isFetching} onClick={() => void accounts.refetch()}>重试</button>
    </p>}
    <nav className="digest-tabs" aria-label="消息来源">
      <button type="button" aria-pressed={official} onClick={() => select('official')}><Building2 size={16} aria-hidden="true" />学校与学院公告</button>
      <button type="button" aria-pressed={!official} onClick={() => select('messages')}><MessagesSquare size={16} aria-hidden="true" />公众号与消息</button>
    </nav>
    <div className="digest-content">
      {showNoticeTools ? <NoticesPage compact /> : showMessageTools ? <MessagesPage /> :
        <LatestMessages key={official ? 'official' : 'wechat'} owner={owner} onManage={openSetup} channel={official ? 'official' : 'wechat'}
          waitingForSettings={official && following.isPending}
          onNoticeSettings={() => setNoticeSettings(true)}
          following={official ? following.data : undefined} onRefresh={official ? () => void following.refetch() : undefined} />}
    </div>
    <Dialog open={noticeSettings} onClose={() => setNoticeSettings(false)} title="院校公告推送">
      {noticeSettings && <FollowingPanel prepareSchedule onSaved={() => setNoticeSettings(false)} />}
    </Dialog>
    <Dialog open={scheduling} onClose={()=>setScheduling(false)} title="关键词定时推送">{scheduling && <ScheduledFollowSettings/>}</Dialog>
    <Dialog open={addingWechat} onClose={() => setAddingWechat(false)} title="添加公众号">
      {addingWechat && <FollowPanel discovery="" candidates={[]} embedded wechatOnly accountsOnly />}
    </Dialog>
    <Dialog open={editing} onClose={closeSetup} title="选择你想关注的来源">
      {editing && <>
        <div className="information-actions">
          <Link to="/research/messages?digest=official&tools=notices" onClick={closeSetup}>公告搜索与订阅</Link>
          <Link to="/research/messages#source-follows" onClick={closeSetup}>管理定时关注</Link>
          <Link to="/research/messages?digest=messages&tools=wechat" onClick={closeSetup}>消息记录与导入</Link>
        </div>
        <FollowingPanel onSubmitReady={registerSchool} onDirtyChange={markSchoolDirty}
          onSaved={() => { if (!wechatDirty.current) closeSetup(); }} />
        <WechatSearch managementOpen onDirtyChange={markWechatDirty}
          onFollowed={() => { if (!schoolDirty.current) closeSetup(); }} />
        <div className="information-actions">
          <button type="button" className="button" disabled={saving} onClick={finishSetup}>
            {saving ? '正在保存…' : '完成选择'}
          </button>
          <button type="button" className="button button--secondary" disabled={saving} onClick={closeSetup}>暂时跳过</button>
        </div>
      </>}
    </Dialog>
  </section>;
}
