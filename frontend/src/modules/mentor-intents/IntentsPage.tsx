import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { formatDate } from '../../shared/format';
import * as api from './api';
import './intents.css';
import SortableIntents from './SortableIntents';
import PersonalInfoEditor from './PersonalInfoEditor';

function ErrorBox({ error, retry }: { error: unknown; retry?: () => unknown }) {
  return <p className="intent-error" role="alert">{api.message(error)} {retry && <button type="button" className="text-link" onClick={retry}>重新读取</button>}</p>;
}
function SourceView({ item, source }: { item: api.Intent; source: api.Source }) {
  const [open, setOpen] = useState(false);
  const query = useQuery({ queryKey: ['mentor-intent-source', item.id, source.id], queryFn: () => api.source(item.id, source.id), enabled: open, retry: false });
  return <li><a href={source.url} target="_blank" rel="noopener noreferrer">{source.title || source.url}</a><p className="intent-muted">读取于 {formatDate(source.fetched_at)}{source.text_truncated ? ' · 仅保存前段' : ''}</p><button type="button" className="text-link" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? '收起快照' : '查看保存时快照'}</button>{open && (query.isPending ? <p role="status">正在读取…</p> : query.isError ? <ErrorBox error={query.error} retry={() => query.refetch()} /> : <pre>{query.data.text}</pre>)}</li>;
}
function Preferences({ item, saved }: { item: api.Intent; saved: (item: api.Intent) => void }) {
  const cache = useQueryClient();
  const [baseRevision, setBaseRevision] = useState(item.revision);
  const [note, setNote] = useState(item.preferences.note || '');
  const [tags, setTags] = useState((item.preferences.tags || []).join('，'));
  const personal = JSON.stringify([item.preferences.personal_info, item.preferences.position]);
  useEffect(() => { setBaseRevision(item.revision); }, [personal]);
  const pending = useRef<{ signature: string; id: string } | null>(null);
  const update = useMutation({ mutationFn: (archived: boolean) => {
    const preferences = { ...item.preferences, note, tags: tags.split(/[,，]/).map(t => t.trim()).filter(Boolean), archived };
    const signature = JSON.stringify(preferences);
    if (pending.current?.signature !== signature) pending.current = { signature, id: crypto.randomUUID() };
    return api.edit(item.id, { request_id: pending.current.id, expected_revision: baseRevision, preferences });
  }, retry: false, onSuccess: result => { setBaseRevision(result.revision); pending.current = null; saved(result); } });
  const reload = useMutation({ mutationFn: () => api.get(item.id), retry: false, onSuccess: result => {
    setBaseRevision(result.revision); saved(result); setNote(result.preferences.note || ''); setTags((result.preferences.tags || []).join('，'));
    pending.current = null; update.reset();
    cache.setQueryData(['mentor-intent', item.id], result);
  } });
  return <form className="intent-form" onSubmit={e => { e.preventDefault(); update.mutate(item.preferences.archived || false); }}>
    <h3>我的备注</h3>
    <label>标签（逗号分隔，最多12个）<input value={tags} maxLength={371} onChange={e => setTags(e.target.value)} placeholder="例如：待读论文，重点了解" /></label>
    <label>私人备注<textarea rows={5} maxLength={4000} value={note} onChange={e => setNote(e.target.value)} /></label>
    <div className="intent-actions"><button className="button button--primary" disabled={update.isPending} type="submit">{update.isPending ? '正在保存…' : '保存选择'}</button><button type="button" className="button button--secondary" disabled={update.isPending} onClick={() => update.mutate(!item.preferences.archived)}>{item.preferences.archived ? '恢复到意向名单' : '归档这条意向'}</button></div>
    {item.revision !== baseRevision && <p className="intent-muted" role="status">其他页面已更新此记录。你的未保存文字仍保留，保存时会检查版本。</p>}{update.isError && <ErrorBox error={update.error} />}<button className="text-link" type="button" disabled={update.isPending || reload.isPending} onClick={() => reload.mutate()}>放弃未保存修改，载入最新版</button>{reload.isError && <ErrorBox error={reload.error} />}
  </form>;
}
function Related({ id }: { id: string }) {
  const query = useQuery({ queryKey: ['mentor-intent-related', id], queryFn: () => api.related(id), retry: false });
  if (query.isPending) return <p role="status">正在读取关联资料…</p>;
  if (query.isError) return <ErrorBox error={query.error} retry={() => query.refetch()} />;
  const groups = [
    { title: '联系准备记录', rows: query.data.preparations, path: '/mentor-outreach?job=' },
    { title: '材料与草稿', rows: query.data.materials, path: '/materials?document=' },
    { title: '申请项目', rows: query.data.applications, path: '/applications?project=' },
  ];
  return <section><h3>关联资料</h3>{groups.map(g => <div key={g.title}><h4>{g.title}</h4>{g.rows.length ? <ul>{g.rows.map(r => <li key={r.id}><Link to={`${g.path}${r.id}`}>{r.title}{r.revision ? ` · v${r.revision}` : ''}</Link></li>)}</ul> : <p className="intent-muted">暂无关联记录</p>}</div>)}</section>;
}
function Detail({ item, saved }: { item: api.Intent; saved: (item: api.Intent) => void }) {
  const navigate = useNavigate();
  const request = useRef(crypto.randomUUID());
  const [showHistory, setShowHistory] = useState(false);
  const history = useQuery({ queryKey: ['mentor-intent-versions', item.id, item.revision], queryFn: () => api.versions(item.id), enabled: showHistory, retry: false });
  const target = { ...item.target, name: item.preferences.personal_info?.name || item.target.name, school: item.preferences.personal_info?.school || item.target.school, department: item.preferences.personal_info?.department || item.target.department };
  return <article className="intent-detail"><header><h2>{target.name}</h2><p>{target.school} · {target.department || '院系待补充'}</p><p className="intent-muted">{item.origin === 'manual' ? '手工登记 · 未核验' : item.origin === 'library' ? `导师库 ${item.dataset_version}` : `保存时画像 v${item.profile_revision}`} · 意向记录 v{item.revision} · {item.preferences.archived ? '已归档' : '意向中'}</p></header>
    <div className="intent-actions">{item.homepage && <a className="button button--secondary" href={item.homepage} target="_blank" rel="noopener noreferrer">公开主页 ↗</a>}{item.discovery_id && item.candidate_index != null && <Link className="button button--secondary" to={`/research?${new URLSearchParams({ discovery: item.discovery_id, candidate: String(item.candidate_index) })}`}>查找招生与评价线索</Link>}</div>
    <section><h3>{item.origin === 'manual' ? '登记的研究线索' : '保存时的研究契合分析'}</h3><p className="intent-prose">{target.fit_reason || '尚未填写'}</p><h3>身份与研究依据</h3>{[...target.identity_evidence, ...target.research_evidence].map((q, i) => <blockquote key={i}>{q.quote} <span className="intent-muted">[{q.source_id}]</span></blockquote>)}{!target.identity_evidence.length && <p className="intent-muted">尚无已读官网身份依据。</p>}<h3>仍需核实</h3><ul><li>当年招生、名额与接收要求仍须核对。</li>{target.unknowns?.map((s, i) => <li key={i}>{s}</li>)}</ul></section>
    <PersonalInfoEditor key={item.id + ":info"} item={item} saved={saved} />
    <Preferences key={item.id} item={item} saved={saved} />
    <section><h3>继续联系准备</h3><p>先检索论文，再选择是否结合个人资料生成邮件。</p>{!item.preferences.archived?<Link className="button button--primary" to={`/mentor-outreach?intent=${item.id}`}>准备联系</Link>:<p>请先恢复收藏，再创建联系准备。</p>}</section>
    <Related id={item.id} />
    <details><summary>保存时参考的本人资料</summary>{(item.profile_facts || []).length ? <ul>{(item.profile_facts || []).map(f => <li key={f.id}><strong>{f.source}</strong>：{f.text}</li>)}</ul> : <p>未保存本人事实条目。</p>}</details>
    <section><h3>保存时的来源</h3>{(item.sources || []).length ? <ul className="intent-sources">{(item.sources || []).map(s => <SourceView key={s.id} item={item} source={s} />)}</ul> : <p className="intent-muted">尚无读取快照；手工链接未自动读取。</p>}</section>
    <button className="text-link" type="button" aria-expanded={showHistory} onClick={() => setShowHistory(!showHistory)}>查看选择历史</button>{showHistory && (history.isPending ? <p role="status">正在读取历史…</p> : history.isError ? <ErrorBox error={history.error} retry={() => history.refetch()} /> : <ol>{history.data.map(v => <li key={v.revision}>v{v.revision} · {formatDate(v.updated_at)} · {v.preferences.archived ? '归档' : '意向中'}<p className="intent-prose">{v.preferences.note || '无备注'}{v.preferences.tags?.length ? ` · ${v.preferences.tags.join('、')}` : ''}</p></li>)}</ol>)}
  </article>;
}
function Comparison({ ids }: { ids: string[] }) {
  const query = useQuery({ queryKey: ['mentor-intents-compare', ...ids], queryFn: () => api.compare(ids), retry: false });
  if (query.isPending) return <p role="status">正在读取比较…</p>;
  if (query.isError) return <ErrorBox error={query.error} retry={() => query.refetch()} />;
  const rows: { title: string; value: (i: api.Intent) => string }[] = [
    { title: '学校 / 院系', value: i => `${i.target.school} / ${i.target.department || '待补充'}` },
    { title: '身份依据', value: i => i.target.identity_evidence.map(q => q.quote).join('\n') || '手工登记，待核验' },
    { title: '研究依据', value: i => i.target.research_evidence.map(q => q.quote).join('\n') || '待补充' },
    { title: '画像与契合判断', value: i => `画像 ${i.profile_revision ? `v${i.profile_revision}` : '未关联'}\n${i.target.fit_reason || '待补充'}` },
    { title: '准备建议', value: i => i.target.preparation },
    { title: '仍需核实', value: i => ['当年招生、名额与接收要求待核实', ...(i.target.unknowns || [])].join('\n') },
    { title: '私人备注', value: i => `${i.preferences.note || '无备注'}` },
  ];
  return <section className="intent-comparison"><h2>并排比较 · {ids.length}位</h2><p className="intent-muted">按各自保存时的资料比较，画像版本和读取时间可能不同。可前往<Link to="/mentor-library/matching">匹配比较</Link>查看库内候选。</p><div className="intent-table-scroll" tabIndex={0} role="region" aria-label="可横向滚动的导师比较表"><table><caption>已选意向导师的依据与本人选择</caption><thead><tr><th scope="col">比较项</th>{query.data.map(i => <th key={i.id} scope="col"><Link to={`?id=${i.id}`}>{i.preferences.personal_info?.name || i.target.name}</Link></th>)}</tr></thead><tbody>{rows.map(r => <tr key={r.title}><th scope="row">{r.title}</th>{query.data.map(i => <td key={i.id}>{r.value(i)}</td>)}</tr>)}<tr><th scope="row">来源与读取时间</th>{query.data.map(i => <td key={i.id}>{(i.sources || []).map(s => <p key={s.id}><a href={s.url} target="_blank" rel="noopener noreferrer">{s.title || s.url}</a><br />{formatDate(s.fetched_at)}</p>)}{!(i.sources || []).length && '无已读来源'}</td>)}</tr></tbody></table></div></section>;
}

export default function IntentsPage() {
  const [params, setParams] = useSearchParams();
  const cache = useQueryClient();
  const [notice, setNotice] = useState('');
  const selected = params.get('id') || '';
  const ids = [...new Set((params.get('compare') || '').split(',').filter(Boolean))].slice(0, 4);
  const filters = new URLSearchParams({ state: 'active', sort: 'position', limit: '1000' });
  const query = useQuery({ queryKey: ['mentor-intents', filters.toString()], queryFn: () => api.list(filters), retry: false });
  const coverage = useQuery({ queryKey: ['mentor-intents', 'coverage'], queryFn: api.coverage, retry: false });
  const detail = useQuery({ queryKey: ['mentor-intent', selected], queryFn: () => api.get(selected), enabled: !!selected, retry: false });
  const exportRows = useMutation({ mutationFn: (format: 'json' | 'csv') => api.download(ids.length ? ids : (query.data?.items || []).map(i => i.id), format), retry: false, onSuccess: () => setNotice('已导出私人意向资料，包含备注和标签。') });
  function set(key: string, value: string) { const next = new URLSearchParams(params); if (value) next.set(key, value); else next.delete(key); setParams(next); }
  function toggle(id: string) { set('compare', (ids.includes(id) ? ids.filter(i => i !== id) : [...ids, id].slice(0, 4)).join(',')); }
  function saved(item: api.Intent) { cache.setQueryData(['mentor-intent', item.id], item); void cache.invalidateQueries({ queryKey: ['mentor-intents'] }); void cache.invalidateQueries({ queryKey: ['mentor-intents-compare'] }); setNotice(`已保存意向记录 v${item.revision}`); }
  return <div className="intents-page"><div className="welcome-heading"><h1>意向导师</h1><div className="intent-actions"><Link className="button button--secondary" to="/mentor-library">发现导师</Link></div></div>
    <p className="intent-muted">在发现导师或匹配比较中点击星标收藏，在这里管理顺序、备注和导师信息。</p>{notice && <p role="status" className="intent-notice">{notice}</p>}
    <div className="intent-toolbar"><span>{query.data ? `${query.data.active}位意向中 · ${query.data.archived}位归档 · 当前${query.data.total}位` : query.isError ? '名单读取失败' : '正在读取名单…'}</span><div className="intent-actions"><button className="text-link" type="button" onClick={() => { void query.refetch(); if (selected) void detail.refetch(); }}>刷新记录</button><button className="button button--secondary" type="button" disabled={exportRows.isPending || !(ids.length || query.data?.items.length)} onClick={() => exportRows.mutate('csv')}>导出CSV</button><button className="button button--secondary" type="button" disabled={exportRows.isPending || !(ids.length || query.data?.items.length)} onClick={() => exportRows.mutate('json')}>导出JSON</button></div></div><p className="intent-muted">勾选2—4位可比较。导出已勾选记录；未勾选时导出当前筛选名单，包含私人备注。</p>{exportRows.isError && <ErrorBox error={exportRows.error} />}
    {ids.length > 0 && <div className="intent-actions intent-selection"><span>已选 {ids.length}/4</span>{ids.map(id => <button type="button" className="text-link" key={id} onClick={() => toggle(id)}>移除 {query.data?.items.find(i => i.id === id)?.target.name || '所选导师'}</button>)}<button type="button" className="text-link" onClick={() => set('compare', '')}>清空选择</button></div>}{ids.length >= 2 && <Comparison ids={ids} />}
    <details className="intent-coverage"><summary>我的来源覆盖台账{coverage.data ? ` · ${coverage.data.schools.length}所院校 / ${coverage.data.source_pages}个已读页面` : ''}</summary><p className="intent-muted">{coverage.data?.note || '仅统计本账号已保存来源，不代表全校或全国覆盖。'}</p>{coverage.isPending ? <p role="status">正在读取…</p> : coverage.isError ? <ErrorBox error={coverage.error} retry={() => coverage.refetch()} /> : coverage.data.schools.length ? <ul>{coverage.data.schools.map(s => <li key={s.school}><strong>{s.school}</strong>：{s.saved_targets}条意向，{s.manual_targets}条手工目标，{s.source_pages}个已读页面；最近读取 {s.last_fetched_at ? formatDate(s.last_fetched_at) : '未知'}</li>)}</ul> : <p>暂无已保存来源。</p>}</details>
    <div className={`intent-layout ${selected ? 'has-selection' : ''}`}><section className="intent-list" aria-label="意向导师名单">{query.isPending ? <p role="status">正在读取名单…</p> : query.isError ? <ErrorBox error={query.error} retry={() => query.refetch()} /> : !query.data.items.length ? <div className="intent-empty"><h2>当前没有符合条件的意向导师</h2><p>可以从<Link to="/mentor-library">发现导师</Link>中选择候选，或从匹配比较中收藏。</p></div> : <SortableIntents items={query.data.items} selected={selected} params={params} ids={ids} toggle={toggle} />}</section><section className="intent-workspace" aria-label="意向导师详情">{selected ? <><button className="text-link intent-back" type="button" onClick={() => set('id', '')}>返回名单</button>{detail.isPending ? <p role="status">正在读取详情…</p> : detail.isError ? <ErrorBox error={detail.error} retry={() => detail.refetch()} /> : <Detail key={detail.data.id} item={detail.data} saved={saved} />}</> : <div className="intent-empty"><h2>选择一位导师</h2><p>查看保存时的依据、编辑私人备注，或继续联系准备。</p><Link to="/mentor-library/matching">匹配比较</Link></div>}</section></div>
  </div>;
}
