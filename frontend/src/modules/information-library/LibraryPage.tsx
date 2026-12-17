import { PageHead } from '../../shared/PageHead';
import { Skeleton } from '../../shared/Skeleton';
import { Dialog } from '../../shared/Dialog';
import { useEffect, useState } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router';
import CandidateClue, { verifiedXhsTitleWarning } from '../xiaohongshu/CandidateClue';
import { completedEvent } from './articleReader';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpRight, Bookmark } from 'lucide-react';
import { request } from '../../shared/http';
import { formatDate, safeExternalUrl } from '../../shared/format';
import { xhsNoteHref } from '../../shared/xhsNoteUrl';
import { useAuth } from '../accounts/AuthProvider';
import { useFiling, FolderTools, CompleteBody, sourceNames } from './Organization';
import SummaryPanel from './SummaryPanel';
import {
  afterBodyCompletion,
  loadAccountPicks,
  picksForAccount,
  saveAccountPicks,
  type Picked,
} from './selection';
import * as api from './api';
import './library.css';

const libraryKinds = ['xhs', 'notice', 'wechat', 'zhihu', 'official', 'message'] as const;

function ItemEditor({ entry, onComplete }: { entry: api.Item; onComplete:(updated:api.Item)=>void }) {
  const cache = useQueryClient();
  const draftKey = `baoyan.information-note.${entry.id}`;
  const [draft] = useState<{ tags: string; note: string } | null>(() => {
    try {
      const saved = JSON.parse(sessionStorage.getItem(draftKey) || 'null');
      if (typeof saved?.tags === 'string' && typeof saved?.note === 'string')
        return {
          tags: saved.tags.slice(0, 500),
          note: saved.note.slice(0, 6000),
        };
    } catch {
      /* Optional draft storage. */
    }
    return null;
  });
  const [tags, setTags] = useState(draft?.tags ?? entry.tags.join('，'));
  const [note, setNote] = useState(draft?.note ?? entry.note);
  const [dirty, setDirty] = useState(!!draft);
  useEffect(() => {
    try {
      if (dirty)
        sessionStorage.setItem(draftKey, JSON.stringify({ tags, note }));
      else sessionStorage.removeItem(draftKey);
    } catch {
      /* Saving still works. */
    }
  }, [draftKey, tags, note, dirty]);
  const mutation = useMutation({
    mutationFn: (active: boolean) =>
      api.edit(entry, {
        active,
        note,
        tags: tags
          .split(/[,，\n]/)
          .map((s) => s.trim())
          .filter(Boolean),
      }),
    onSuccess: (updated) => {
      try {
        sessionStorage.removeItem(draftKey);
      } catch {
        /* Optional storage. */
      }
      setDirty(false);
      cache.setQueryData([...api.key, 'item', entry.id], updated);
      void cache.invalidateQueries({ queryKey: api.key });
    },
  });
  const [postOpen, setPostOpen] = useState(false);
  const [copiedTitle, setCopiedTitle] = useState(false);
  const [linkCopy, setLinkCopy] = useState('');
  const snapshot = entry.snapshot;
  const external = safeExternalUrl(entry.url);
  const url = external ? xhsNoteHref(external) ?? external : undefined;
  const platformTitle = entry.snapshot.warnings?.includes(verifiedXhsTitleWarning) ? entry.snapshot.title : undefined;
  const warnings = (entry.snapshot.warnings ?? []).filter(warning => warning !== verifiedXhsTitleWarning);
  return (
    <article className="information-detail">
      <div className="information-detail-heading">
        <span>
          {sourceNames[entry.kind]}
        </span>
        <span>{entry.active ? '已收藏' : '已取消收藏'}</span>
      </div>
      <h2>{entry.title}</h2>
      <p className="information-muted">
        来源读取于 {formatDate(entry.fetched_at)}
        。{entry.snapshot.text ? '已保存收藏时的正文。' : '已保存来源链接。'}
      </p>
      <div className="information-actions">
        {entry.origin_path && <Link to={entry.origin_path}>回到来源记录</Link>}
        {url && (
          <a href={url} target="_blank" rel="noopener noreferrer">
            打开原文 <ArrowUpRight size={15} aria-hidden="true" />
          </a>
        )}
      </div>
      {entry.kind === 'xhs' && <>
        {url && <button type="button" onClick={async () => {
          try { await navigator.clipboard.writeText(url); setLinkCopy('链接已复制，可粘贴到浏览器或小红书尝试打开。'); }
          catch { setLinkCopy('复制失败，请使用打开原文链接。'); }
        }}>复制链接</button>}
        {linkCopy && <p role="status">{linkCopy}</p>}
        <button type="button" onClick={() => setPostOpen(true)}>阅读笔记</button>
        {postOpen && <Dialog open={postOpen} onClose={() => setPostOpen(false)} title="笔记阅读">
          <h3>{entry.title}</h3>
          {snapshot.text
            ? <pre className="information-source">{snapshot.text}</pre>
            : <CandidateClue title={platformTitle} />}
          {snapshot.text_truncated && <p>正文不完整。</p>}
          {url && <a href={url} target="_blank" rel="noopener noreferrer">打开原始链接</a>}
          {platformTitle && snapshot.text && <button type="button" onClick={async () => {
            try { await navigator.clipboard.writeText(platformTitle); setCopiedTitle(true); }
            catch { setCopiedTitle(false); }
          }}>复制标题</button>}
          {copiedTitle && <p role="status">标题已复制</p>}
        </Dialog>}
      </>}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate(entry.active);
        }}
      >
        <label>
          标签
          <input
            aria-label="收藏标签"
            value={tags}
            maxLength={500}
            placeholder="例如：社会学，英语面试"
            onChange={(e) => {
              setTags(e.target.value);
              setDirty(true);
            }}
          />
          <small>逗号分隔，最多12个，每个40字。</small>
        </label>
        <label>
          私人笔记
          <textarea
            aria-label="私人笔记"
            rows={5}
            value={note}
            maxLength={6000}
            placeholder="记录你的判断、疑问或准备事项"
            onChange={(e) => {
              setNote(e.target.value);
              setDirty(true);
            }}
          />
        </label>
        <div className="information-actions">
          <button
            className="button button--primary"
            disabled={mutation.isPending || !dirty}
          >
            保存标签与笔记
          </button>
          <button
            type="button"
            className="button button--secondary"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate(!entry.active)}
          >
            {entry.active ? '取消收藏并保存笔记' : '恢复收藏并保存笔记'}
          </button>
        </div>
        {dirty && (
          <p className="information-muted">
            有未保存的修改；切换资料前请保存。
          </p>
        )}
        {!dirty && entry.revision > 1 && <p role="status">已保存</p>}
        {mutation.isError && (
          <p role="alert">
            {api.message(mutation.error)}{' '}
            <button
              type="button"
              className="text-link"
              onClick={() =>
                cache.invalidateQueries({
                  queryKey: [...api.key, 'item', entry.id],
                })
              }
            >
              重新载入
            </button>
          </p>
        )}
      </form>
      <details open>
        <summary>收藏时的原文</summary>
        {entry.snapshot.text ? <pre className="information-source">{entry.snapshot.text}</pre>
          : entry.kind === 'message' ? <p>打开来源记录查看当前可访问的消息。</p> : <>
            {entry.kind === 'xhs' ? <CandidateClue title={platformTitle} />
              : entry.snapshot.preview && <p>检索摘录：{entry.snapshot.preview}</p>}
            <CompleteBody entry={entry} onComplete={onComplete} />
          </>}
      </details>
      {(entry.snapshot.text_truncated ||
        warnings.length > 0) && (
        <p className="information-muted">
          {entry.snapshot.text_truncated
            ? '正文不完整。'
            : ''}{' '}
          {warnings.join('；')}
        </p>
      )}
    </article>
  );
}

export default function LibraryPage() {
  const [params] = useSearchParams();
  const oldSearch = !params.has('item') && !params.has('summary') &&
    (params.get('scope') === 'history' || params.has('topic') || params.has('experienceFolder'));
  if (oldSearch) {
    const target = new URLSearchParams({ q: params.get('q') || params.get('topic') || '' });
    const folder = params.get('folder') || params.get('experienceFolder');
    if (folder && folder !== 'unfiled') target.set('folder', folder);
    return <Navigate replace to={'/research?' + target} />;
  }
  return <section className="information-page favorites-page">
      <div className="information-header"><PageHead title={<><Bookmark size={26} aria-hidden="true" /> 收藏夹</>} actions={<Link className="button button--secondary" to="/research">去经验搜集</Link>} /></div>
    <SavedLibrary />
  </section>;
}

function readStoredPicks(userId: string | null): Picked[] {
  try {
    return loadAccountPicks(sessionStorage, userId);
  } catch {
    return [];
  }
}

function SavedLibrary() {
  const { user } = useAuth();
  const userId = user?.id ?? null;
  const [action, setAction] = useState<"folder" | "link" | null>(null);
  const [params, setParams] = useSearchParams();
  const [accountId, setAccountId] = useState<string | null>(userId);
  const [picked, setPicked] = useState<Picked[]>(() => readStoredPicks(userId));
  // Replace the selection before paint when the account changes, so the previous
  // account's titles are not shown and its ids are not written into the new key.
  let active = picked;
  if (accountId !== userId) {
    try {
      active = picksForAccount(accountId, userId, picked, sessionStorage);
    } catch {
      active = [];
    }
    setAccountId(userId);
    setPicked(active);
  }
  useEffect(() => {
    if (!userId || accountId !== userId) return;
    try {
      saveAccountPicks(sessionStorage, userId, active);
    } catch {
      /* Optional storage. */
    }
  }, [accountId, active, userId]);
  const filing = useFiling(userId, ids=>setPicked(rows=>rows.filter(row=>!ids.includes(row.id))));
  const ids = active.map(row=>row.id);
  const folder=params.get('folder') || '';
  const query = (params.get('q') || '').slice(0, 200);
  const rawKind = params.get('kind');
  const availableKinds = libraryKinds;
  const kind = availableKinds.find(value => value === rawKind) ?? '';
  useEffect(() => {
    if (rawKind === null || kind) return;
    const next = new URLSearchParams(params);
    next.delete('kind');
    if (!next.size) next.set('scope', 'library');
    setParams(next, { replace: true });
  }, [kind, params, rawKind, setParams]);
  const tag = (params.get('tag') || '').slice(0, 40);
  const archived = params.get('archived') === 'true';
  const offset = Math.min(
    100000,
    Math.max(0, Number(params.get('offset')) || 0),
  );
  useEffect(() => {
    const complete = (event: Event) => setPicked(rows => afterBodyCompletion(rows, (event as CustomEvent<api.Item>).detail));
    window.addEventListener(completedEvent, complete);
    return () => window.removeEventListener(completedEvent, complete);
  }, []);
  const selected = params.get('item') || '';
  const options = new URLSearchParams({
    query,
    offset: String(offset),
    limit: '20',
  });
  if (kind) options.set('kind', kind);
  if (folder) options.set('folder', folder);
  options.set('active', String(!archived));
  if (tag) options.set('tag', tag);
  const endpoint = `/information-library/items?${options}`;
  const list = useQuery({
    queryKey: [...api.key, 'list', endpoint],
    queryFn: ({ signal }) =>
      request<api.Page>(endpoint, { signal }),
  });
  const currentPage = list.isError ? undefined : list.data;
  const detail = useQuery({
    queryKey: [...api.key, 'item', selected],
    enabled: !!selected,
    queryFn: ({ signal }) => api.item(selected, signal),
    refetchOnWindowFocus: false,
  });
  const update = (change: Record<string, string>) => {
    const next = new URLSearchParams(params);
    next.delete('offset');
    for (const [k, v] of Object.entries(change))
      v ? next.set(k, v) : next.delete(k);
    if (!next.size) next.set('scope', 'library');
    setParams(next);
  };
  return (
    <section className="favorites-content">
      <aside className="favorites-sidebar"><FolderTools
        action={action} setAction={setAction} folder={folder}
        choose={folder => update({ folder, item: '', summary: '' })}
        dropProps={filing.dropProps}
      />
      <div className="favorites-filters">
        <label>
          来源
          <select
            aria-label="来源"
            value={kind}
            onChange={(e) => update({ kind: e.target.value })}
          >
            <option value="">全部来源</option>
            {availableKinds.map(value => <option key={value} value={value}>{sourceNames[value]}</option>)}
          </select>
        </label>
        <label>
          标签
          <select
            aria-label="标签"
            value={tag}
            onChange={(e) => update({ tag: e.target.value })}
          >
            <option value="">全部标签</option>
            {(list.data && 'tags' in list.data ? list.data.tags : []).map(
              (t) => (
                <option key={t}>{t}</option>
              ),
            )}
          </select>
        </label>
        <label>
          收藏状态
          <select
            aria-label="收藏状态"
            value={String(archived)}
            onChange={(e) => update({ archived: e.target.value })}
          >
            <option value="false">已收藏</option>
            <option value="true">已取消</option>
          </select>
        </label>
      </div>
      </aside><div className="favorites-main">
      <div className="filing-bar">
        {ids.length ? <>
          <span>已选 {ids.length} 条</span>
          <button type="button" className="button button--primary" onClick={()=>filing.open(ids)}>移到文件夹</button>
          <button type="button" className="text-link" onClick={()=>setPicked([])}>取消选择</button>
        </> : !archived && <span className="information-muted">拖到文件夹，或勾选多条一起移动</span>}
        {filing.feedback}
      </div>
      <details className="favorites-summary" open={!!params.get('summary')}>
        <summary>整理与笔记{active.length > 0 ? ' · 已选 ' + active.length + ' 条' : ''}</summary>
        <SummaryPanel selected={active} clear={() => setPicked([])} />
      </details>
      {list.isError && (
        <p role="alert">
          {api.message(list.error)}{' '}
          <button
            type="button"
            className="text-link"
            onClick={() => list.refetch()}
          >
            重试
          </button>
        </p>
      )}
      <div className={`information-layout${selected ? ' has-detail' : ''}`}>
        <div className="information-list">
          {list.isPending && <div role="status"><p>正在读取资料…</p><Skeleton height="var(--space-16)" /><Skeleton height="var(--space-16)" /></div>}
          {currentPage && <p role="status">共{currentPage.total}条收藏记录</p>}
          {currentPage?.total === 0 && (
            <div className="information-empty favorites-empty">
              <Bookmark size={42} strokeWidth={1.4} aria-hidden="true" />
              <h2>这里还没有收藏</h2>
              <p>{tag || kind || archived ? '试试其他筛选条件。' : '从一份夏令营通知开始，留住原文和你的笔记。'}</p>
              <div className="information-actions"><Link className="button button--primary" to="/research">去经验搜集<ArrowUpRight size={16} /></Link><button type="button" className="button button--secondary" onClick={()=>setAction('link')}>粘贴链接</button></div>
              {!!(tag || kind || archived || params.get('q')) && <button
                className="text-link"
                onClick={() =>
                  update({ q: '', kind: '', tag: '', archived: '' })
                }
              >
                清除筛选
              </button>}
            </div>
          )}
          <ul>
            {currentPage?.items.map((row) =>
              (
                <li
                  key={row.id}
                  {...(row.active ? filing.drag(ids.includes(row.id) ? ids : [row.id]) : {})}
                  className={row.id === selected ? 'is-selected' : ''}
                >
                  {row.active && <button type="button" className="text-link filing-single" onClick={()=>filing.open([row.id])}>移到文件夹</button>}
                  {row.active && (
                    <label className="information-pick">
                      <input
                        type="checkbox"
                        checked={active.some((p) => p.id === row.id)}
                        onChange={(e) =>
                          setPicked((current) =>
                            e.target.checked
                              ? [
                                  ...current,
                                  {
                                    id: row.id,
                                    title: row.title,
                                    snapshot_sha256: row.snapshot_sha256,
                                  },
                                ]
                              : current.filter((p) => p.id !== row.id),
                          )
                        }
                      />
                      选择资料
                    </label>
                  )}
                  <span className="information-muted">
                    {sourceNames[row.kind]} ·{' '}
                    {formatDate(row.fetched_at)}
                  </span>
                  <h2>
                    <Link
                      draggable={false} title={row.title}
                      to={`?${new URLSearchParams({ ...Object.fromEntries(params), item: row.id })}`}
                    >
                      {row.title}
                    </Link>
                  </h2>
                  <p className="information-excerpt">{row.excerpt}</p>
                  {row.tags.length > 0 && (
                    <p className="information-tags">{row.tags.join(' · ')}</p>
                  )}
                  {row.note && (
                    <p className="information-excerpt">笔记：{row.note}</p>
                  )}
                </li>
              ),
            )}
          </ul>
          {(currentPage?.total ?? 0) > 20 && (
            <div className="information-pagination">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() =>
                  update({ offset: String(Math.max(0, offset - 20)) })
                }
              >
                上一页
              </button>
              <span>第{Math.floor(offset / 20) + 1}页</span>
              <button
                type="button"
                disabled={offset + 20 >= (currentPage?.total ?? 0)}
                onClick={() => update({ offset: String(offset + 20) })}
              >
                下一页
              </button>
            </div>
          )}
        </div>
        {selected && (
          <div><button type="button" className="text-link favorites-close" onClick={()=>update({item:''})}>返回收藏列表</button>
            {detail.isPending ? (
              <div role="status"><p>正在读取收藏…</p><Skeleton height="var(--space-16)" /></div>
            ) : detail.isError ? (
              <p role="alert">
                {api.message(detail.error)}{' '}
                <button className="text-link" onClick={() => detail.refetch()}>
                  重试
                </button>
              </p>
            ) : (
              detail.data && (
                <ItemEditor
                  key={`${detail.data.id}:${detail.data.revision}`}
                  entry={detail.data}
                  onComplete={updated=>setPicked(rows=>afterBodyCompletion(rows, updated))}
                />
              )
            )}
          </div>
        )}
      </div>
      </div>
    </section>
  );
}
