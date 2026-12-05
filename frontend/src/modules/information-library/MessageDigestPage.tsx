import { PageHead } from '../../shared/PageHead';
import { useCallback, useRef, useState } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { request } from '../../shared/http';
import { Dialog } from '../../shared/Dialog';
import { useAuth } from '../accounts/AuthProvider';
import FollowingPanel from '../notices/FollowingPanel';
import * as notices from '../notices/api';
import NoticesPage from '../notices/NoticesPage';
import LatestMessages from './LatestMessages';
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
    queryKey: ['information-follows', 'personal-wechat', 'follows'],
    queryFn: () => request<unknown[]>('/information-search/wechat-accounts'),
  });
  const following = useQuery({ queryKey: ['notice-following'], queryFn: notices.following });
  const management = params.get('tools') === 'notices' || params.has('q') || hash === '#following-title';
  const official = management || params.has('notice') || params.has('job') || params.get('digest') === 'official'
    || (pathname === '/notices' && !params.has('alert') && params.get('digest') !== 'messages');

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
    <div className="digest-heading"><PageHead title={<span id="digest-title">消息速递</span>} description={following.isSuccess && accounts.isSuccess ? `${count} 个关注来源` : undefined} actions={<button type="button" className="button" onClick={openSetup}>＋ 管理关注</button>} /></div>
    <nav className="digest-tabs" aria-label="消息来源">
      <button type="button" aria-pressed={official} onClick={() => select('official')}>学校与学院公告</button>
      <button type="button" aria-pressed={!official} onClick={() => select('messages')}>公众号与消息</button>
    </nav>
    <div className={`digest-workspace${showNoticeTools || showMessageTools ? ' has-tools' : ''}`}><div className="digest-content">
      {showNoticeTools ? <NoticesPage compact /> : showMessageTools ? <MessagesPage /> :
        <LatestMessages owner={owner} channel={official ? 'official' : 'wechat'} />}
    </div>
    {!editing && !showNoticeTools && !showMessageTools && <aside className="digest-tools-panel" aria-label="消息工具">
      <h2>管理关注</h2>
      <a href="/research/messages?digest=official&tools=notices">公告搜索与订阅</a>
      <a href="/research/messages#source-follows">管理定时关注</a>
      <a href="/research/messages?digest=messages&tools=wechat">消息记录与导入</a>
    </aside>}</div>
    <Dialog open={editing} onClose={closeSetup} title="选择你想关注的来源">
      {editing && <>
        <div className="information-actions"><a href="/research/messages?digest=official&tools=notices">公告搜索与订阅</a><a href="/research/messages#source-follows">管理定时关注</a><a href="/research/messages?digest=messages&tools=wechat">消息记录与导入</a></div>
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
