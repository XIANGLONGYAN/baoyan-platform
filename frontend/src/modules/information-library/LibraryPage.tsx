import { SearchForm } from '../information-search/UnifiedSearchPage';
import CandidateClue, { verifiedXhsTitleWarning } from '../xiaohongshu/CandidateClue';
import { completedEvent } from './articleReader';
import ExperienceRecommendations from './ExperienceRecommendations';
import { useEffect, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpRight, Bookmark, Search } from 'lucide-react';
import { request } from '../../shared/http';
import { formatDate, safeExternalUrl } from '../../shared/format';
import { FolderTools, CompleteBody, sourceNames } from './Organization';
import CaptureButton from './CaptureButton';
import SummaryPanel from './SummaryPanel';
import { afterBodyCompletion, type Picked } from './selection';
import * as api from './api';
import './library.css';

const historyKinds = ['xhs', 'notice'] as const;
const libraryKinds = [...historyKinds, 'wechat', 'zhihu', 'official', 'message'] as const;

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
  const url = safeExternalUrl(entry.url);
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
        。{entry.snapshot.text ? '这份收藏保留首次加入的正文快照。' : '这份收藏已保留来源链接。'}
      </p>
      <div className="information-actions">
        {entry.origin_path && <Link to={entry.origin_path}>回到来源记录</Link>}
        {url && (
          <a href={url} target="_blank" rel="noopener noreferrer">
            打开原文 <ArrowUpRight size={15} aria-hidden="true" />
          </a>
        )}
      </div>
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
            ? '正文保存范围有限，已标记截断。'
            : ''}{' '}
          {warnings.join('；')}
        </p>
      )}
    </article>
  );
}

export default function LibraryPage() {
  const [params] = useSearchParams();
  const saved = ['item', 'summary', 'folder', 'scope', 'q', 'kind', 'tag', 'archived', 'offset']
    .some(key => params.has(key));
  return <section className="information-page">
      <header className="information-header">
        <div>
          <h1>收藏与笔记</h1>
        </div>
        <div className="information-actions">
          <Link to="/research/messages">关注与消息</Link>
          <Link className="button button--secondary" to="/research">
            返回信息搜集
          </Link>
        </div>
      </header>
    <nav className="information-tabs library-view-tabs" aria-label="收藏与笔记栏目">
      <Link to="/research/library" aria-current={!saved ? 'page' : undefined}>发现经验</Link>
      <Link to="?scope=library" aria-current={saved ? 'page' : undefined}>我的收藏</Link>
    </nav>
    {saved ? <SavedLibrary /> : <>
      <SearchForm key={params.toString()} params={new URLSearchParams()} experience
        initialQuery={(params.get('topic') || '').slice(0, 1000)} />
      <ExperienceRecommendations folderId={params.get('experienceFolder')} />
    </>}
  </section>;
}

function SavedLibrary() {
  const [action, setAction] = useState<"folder" | "link" | null>(null);
  const [params, setParams] = useSearchParams();
  const [picked, setPicked] = useState<Picked[]>(() => {
    try {
      const rows = JSON.parse(
        sessionStorage.getItem('baoyan.information-picks') || '[]',
      );
      return Array.isArray(rows)
        ? rows
            .filter(
              (p) =>
                typeof p.id === 'string' &&
                typeof p.snapshot_sha256 === 'string' &&
                typeof p.title === 'string',
            )
            .slice(0, 2000)
        : [];
    } catch {
      return [];
    }
  });
  useEffect(() => {
    try {
      sessionStorage.setItem(
        'baoyan.information-picks',
        JSON.stringify(picked),
      );
    } catch {
      /* Optional storage. */
    }
  }, [picked]);
  const folder=params.get('folder') || '';
  const scope = params.get('scope') === 'history' ? 'history' : 'library';
  const query = (params.get('q') || '').slice(0, 200);
  const rawKind = params.get('kind');
  const availableKinds = scope === 'history' ? historyKinds : libraryKinds;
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
  const [search, setSearch] = useState(query);
  useEffect(() => setSearch(query), [query]);
  const options = new URLSearchParams({
    query,
    offset: String(offset),
    limit: '20',
  });
  if (kind) options.set('kind', kind);
  if (scope === 'library') {
    if(folder) options.set('folder',folder);
    options.set('active', String(!archived));
    if (tag) options.set('tag', tag);
  }
  const endpoint = `/information-library/${scope === 'library' ? 'items' : 'sources'}?${options}`;
  const list = useQuery({
    queryKey: [...api.key, 'list', endpoint],
    queryFn: ({ signal }) =>
      request<api.Page | api.SourcePage>(endpoint, { signal }),
  });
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
  const submit = (e: FormEvent) => {
    e.preventDefault();
    update({ q: search.trim() });
  };
  return (
    <section className="information-page">
      <div className="information-tabs" role="group" aria-label="资料范围">
        <button
          type="button"
          aria-pressed={scope === 'library'}
          onClick={() => update({ scope: '', item: '' })}
        >
          <Bookmark size={16} aria-hidden="true" />
          收藏资料
        </button>
        <button
          type="button"
          aria-pressed={scope === 'history'}
          onClick={() =>
            update({
              scope: 'history', item: '', tag: '', archived: '',
              kind: historyKinds.find(value => value === kind) ?? '',
            })
          }
        >
          <Search size={16} aria-hidden="true" />
          搜索已存资料
        </button>
      </div>
      {scope==='library'&&<FolderTools action={action} setAction={setAction} folder={folder} choose={folder=>update({folder,item:'',summary:''})} ids={picked.map(p=>p.id)} clear={()=>setPicked([])}/>}
      <form className="information-filters"  onSubmit={submit}>
        <label>
          检索正文、标题{scope === 'library' ? '或笔记' : ''}
          <input
            type="search"
            maxLength={200}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="多个关键词用空格分开"
          />
        </label>
        <details><summary>筛选来源与标签</summary><label>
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
        {scope === 'library' && (
          <>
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
          </>
        )}
        </details><button className="button button--primary">搜索</button>
      </form>
      <SummaryPanel selected={picked} clear={() => setPicked([])} />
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
          <p role="status">
            {list.isPending
              ? '正在读取资料…'
              : `共${list.data?.total ?? 0}条${scope === 'library' ? '收藏记录' : '已存来源'}`}
          </p>
          {list.data?.total === 0 && (
            <div className="information-empty">
              {scope==='library' && <div><Link to="/research">去信息搜集</Link> · <button type="button" className="text-link" onClick={() => setAction('link')}>粘贴链接</button></div>}
              <h2>
                {scope === 'library'
                  ? '当前没有符合条件的收藏'
                  : '没有找到已存正文'}
              </h2>
              <p>
                {query || tag || kind
                  ? '可以换一组关键词或清除筛选条件。'
                  : scope === 'library'
                    ? '在调研结果或官方通知中点“收藏到信息库”，也可以先搜索已有资料。'
                    : '完成一次调研后，可以在这里跨任务搜索已读取的正文。'}
              </p>
              <button
                className="text-link"
                onClick={() =>
                  update({ q: '', kind: '', tag: '', archived: '' })
                }
              >
                清除筛选
              </button>
            </div>
          )}
          <ul>
            {list.data?.items.map((row) =>
              'snapshot_sha256' in row ? (
                <li
                  key={row.id}
                  className={row.id === selected ? 'is-selected' : ''}
                >
                  {row.active && (
                    <label className="information-pick">
                      <input
                        type="checkbox"
                        checked={picked.some((p) => p.id === row.id)}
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
              ) : (
                <li
                  key={`${row.capture.kind}:${row.capture.task_id || row.capture.notice_id}:${row.capture.note_id || row.capture.source_revision}`}
                >
                  <span className="information-muted">
                    {row.capture.kind === 'xhs' ? '小红书' : '官方通知'} ·{' '}
                    {formatDate(row.fetched_at)}
                  </span>
                  <h2>{row.title}</h2>
                  <p className="information-excerpt">{row.excerpt}</p>
                  <div className="information-actions">
                    <Link to={row.origin_path}>回到来源记录</Link>
                    <CaptureButton source={row.capture} />
                  </div>
                </li>
              ),
            )}
          </ul>
          {(list.data?.total ?? 0) > 20 && (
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
                disabled={offset + 20 >= (list.data?.total ?? 0)}
                onClick={() => update({ offset: String(offset + 20) })}
              >
                下一页
              </button>
            </div>
          )}
        </div>
        {selected && (
          <div>
            {detail.isPending ? (
              <p role="status">正在读取收藏…</p>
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
    </section>
  );
}
