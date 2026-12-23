import { useCallback, useRef, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router';
import { useQuery } from '@tanstack/react-query';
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
  const [findingWechat, setFindingWechat] = useState(false);
  const schoolDirty = useRef(false);
  const markSchoolDirty = useCallback((value: boolean) => { schoolDirty.current = value; }, []);
  const [saving, setSaving] = useState(false);
  const setupSession = useRef(0);
  const schoolSubmit = useRef<(() => Promise<boolean>) | null>(null);
  const registerSchool = useCallback((submit: () => Promise<boolean>) => {
    schoolSubmit.current = submit;
  }, []);
  const following = useQuery({ queryKey: ['notice-following'], queryFn: notices.following,
    refetchInterval: query => query.state.data?.running ? 5000 : 60000 });
  const management = params.get('tools') === 'notices' || params.has('q') || hash === '#following-title';
  const official = management || params.has('notice') || params.has('job') || params.get('digest') === 'official'
    || (pathname === '/notices' && !params.has('alert') && params.get('digest') !== 'messages');

  const showNoticeTools = official && (management || params.has('notice') || params.has('job'));
  const showMessageTools = !official && (params.has('alert') || params.get('tools') === 'wechat');

  function openSetup() {
    setupSession.current += 1;
    schoolSubmit.current = null;
    schoolDirty.current = false;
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

  const count = following.data?.targets?.length ?? 0;
  return <section className="message-digest" aria-labelledby="digest-title">
    <div className="digest-heading">
      <PageHead title={<span id="digest-title">消息速递</span>}
        description={count > 0 && following.isSuccess ? `已关注 ${count} 个院校来源` : undefined}
        actions={<>
          <button type="button" className="button button--secondary" onClick={() => setScheduling(true)}>关键词定时推送</button>
          {!official && <button type="button" className="button button--secondary" onClick={() => setFindingWechat(true)}>查找公众号</button>}
          <button type="button" className="button" onClick={openSetup}>＋ 管理关注</button>
        </>} />
    </div>
    <nav className="digest-tabs" aria-label="消息来源">
      <button type="button" aria-pressed={official} onClick={() => select('official')}><Building2 size={16} aria-hidden="true" />学校与学院公告</button>
      <button type="button" aria-pressed={!official} onClick={() => select('messages')}><MessagesSquare size={16} aria-hidden="true" />消息与记录</button>
    </nav>
    <div className="digest-content">
      {showNoticeTools ? <NoticesPage compact /> : showMessageTools ? <MessagesPage /> :
        <LatestMessages key={official ? 'official' : 'wechat'} owner={owner} onManage={official ? openSetup : () => setFindingWechat(true)} channel={official ? 'official' : 'wechat'}
          waitingForSettings={official && following.isPending}
          onNoticeSettings={() => setNoticeSettings(true)}
          following={official ? following.data : undefined} onRefresh={official ? () => void following.refetch() : undefined} />}
    </div>
    <Dialog open={noticeSettings} onClose={() => setNoticeSettings(false)} title="院校公告推送">
      {noticeSettings && <FollowingPanel prepareSchedule onSaved={() => setNoticeSettings(false)} />}
    </Dialog>
    <Dialog open={scheduling} onClose={()=>setScheduling(false)} title="关键词定时推送">{scheduling && <ScheduledFollowSettings/>}</Dialog>
    <Dialog open={findingWechat} onClose={() => setFindingWechat(false)} title="查找公众号">
      {findingWechat && <WechatSearch />}
    </Dialog>
    <Dialog open={editing} onClose={closeSetup} title="选择你想关注的来源">
      {editing && <>
        <div className="information-actions">
          <Link to="/research/messages?digest=official&tools=notices" onClick={closeSetup}>公告搜索与订阅</Link>
          <Link to="/research/messages?digest=messages&tools=wechat" onClick={closeSetup}>消息记录与导入</Link>
          <Link to="/research/messages?digest=messages&tools=wechat" onClick={closeSetup}>消息记录与导入</Link>
        </div>
        <FollowingPanel onSubmitReady={registerSchool} onDirtyChange={markSchoolDirty}
          onSaved={closeSetup} />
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
