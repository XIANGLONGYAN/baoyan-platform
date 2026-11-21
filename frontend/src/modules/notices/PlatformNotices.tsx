import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { date } from '../applications/api';
import * as api from './api';

export default function PlatformNotices() {
  const cache = useQueryClient();
  const [offset, setOffset] = useState(0), [unread, setUnread] = useState(false);
  const [opened, setOpened] = useState<string | null>(null), [compose, setCompose] = useState(false);
  const [title, setTitle] = useState(''), [content, setContent] = useState('');
  const pending = useRef<{ signature: string; id: string } | null>(null);
  const list = useQuery({ queryKey: ['platform-notices', offset, unread], queryFn: () => api.bulletins(offset, unread), refetchInterval: 60000 });
  const refresh = () => cache.invalidateQueries({ queryKey: ['platform-notices'] });
  const read = useMutation({ mutationFn: api.readBulletin, onSuccess: refresh });
  const publish = useMutation({ mutationFn: () => {
    const signature = JSON.stringify([title, content]);
    if (pending.current?.signature !== signature) pending.current = { signature, id: crypto.randomUUID() };
    return api.publishBulletin({ request_id: pending.current.id, title, content });
  }, onSuccess: () => { pending.current = null; setTitle(''); setContent(''); setCompose(false); setOffset(0); setUnread(false); void refresh(); } });
  const withdraw = useMutation({ mutationFn: api.withdrawBulletin, onSuccess: () => { setOpened(null); void refresh(); } });
  const selected = list.data?.items.find(n => n.id === opened);
  return <section className="platform-notices notice-search" aria-labelledby="platform-title">
    <div className="notice-section-heading"><div><h2 id="platform-title">平台通知</h2><p className="notice-muted">研路 AI 发布的站内消息 · {list.data?.unread ?? '—'} 条未读</p></div>{list.data?.can_publish && <button className="button button--primary" onClick={() => { publish.reset(); setCompose(true); }}>发布平台通知</button>}</div>
    <label className="notice-check"><input type="checkbox" checked={unread} onChange={e => { setUnread(e.target.checked); setOffset(0); setOpened(null); }}/>只看未读平台通知</label>
    {list.isPending ? <p role="status">正在读取平台通知…</p> : list.isError ? <p role="alert">{api.message(list.error)}<button className="text-link" onClick={() => list.refetch()}>重试</button></p> : <>
      {!list.data.items.length && <p className="notice-muted">{unread ? '暂时没有未读平台通知。' : '暂时没有平台通知。'}</p>}
      <ul className="platform-notice-list">{list.data.items.map(n => <li key={n.id}><button className="platform-notice-title" onClick={() => { setOpened(n.id); read.reset(); withdraw.reset(); }}><strong>{n.title}</strong><span>{n.read_at ? '已读' : '未读'} · {date(n.published_at)}</span></button></li>)}</ul>
      <div className="notice-pagination"><button className="text-link" disabled={!offset} onClick={() => { setOffset(Math.max(0, offset - 20)); setOpened(null); }}>上一页</button><span>共 {unread ? list.data.unread : list.data.total} 条</span><button className="text-link" disabled={offset + 20 >= (unread ? list.data.unread : list.data.total)} onClick={() => { setOffset(offset + 20); setOpened(null); }}>下一页</button></div>
    </>}
    {selected && <Dialog open title={selected.title} onClose={() => setOpened(null)}><p className="notice-muted">平台通知 · {date(selected.published_at)}</p><div className="platform-notice-content">{selected.content}</div><div className="notice-actions"><button className="button button--primary" disabled={!!selected.read_at || read.isPending} onClick={() => read.mutate(selected.id)}>{selected.read_at ? '已记录阅读' : '标记平台通知已读'}</button>{list.data?.can_publish && <button className="button button--secondary" disabled={withdraw.isPending} onClick={() => { if (window.confirm('撤回后所有用户将不再看到这条通知。确定撤回？')) withdraw.mutate(selected.id); }}>撤回通知</button>}</div>{(read.isError || withdraw.isError) && <p role="alert">{api.message(read.error || withdraw.error)}</p>}{selected.read_at && <p role="status" className="notice-muted">已读时间：{date(selected.read_at)}</p>}</Dialog>}
    {compose && <Dialog open title="发布平台通知" onClose={() => { if (!publish.isPending) setCompose(false); }}><form onSubmit={e => { e.preventDefault(); publish.mutate(); }} className="notice-import-form"><p>发布后，所有已登录用户都可以在官方公告页看到这条平台通知。</p><fieldset disabled={publish.isPending}><label>通知标题<input required maxLength={160} value={title} onChange={e => setTitle(e.target.value)}/></label><label>通知正文<textarea required rows={8} maxLength={12000} value={content} onChange={e => setContent(e.target.value)}/></label><button className="button button--primary" disabled={!title.trim() || !content.trim()}>{publish.isPending ? '正在发布…' : '确认发布给全体用户'}</button></fieldset>{publish.isError && <p role="alert">{api.message(publish.error)}</p>}</form></Dialog>}
  </section>;
}
