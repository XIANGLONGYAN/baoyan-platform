import { useEffect, useLayoutEffect, useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as api from './api';
import NoticeSearch from './NoticeSearch';

const blank = (): api.FollowTarget => ({ school: '', department: '', source_url: '' });
const date = (value?: string | null) => value ? new Date(value).toLocaleString('zh-CN') : '尚未完成首次检查';

export function NewsTicker() {
  const feed = useQuery({ queryKey: ['following-feed'], queryFn: api.followingFeed, refetchInterval: 15000 });
  const [paused, setPaused] = useState(false);
  if (!feed.data?.items.length) return null;
  return <section className="notice-news-ticker" aria-label="关注院校最新通知">
    <strong>最新通知 <small>{feed.data.unread}条未读</small></strong>
    <div className="notice-news-window"><div className={`notice-news-track${paused ? ' is-paused' : ''}`} style={{ animationDuration: `${Math.max(36, feed.data.items.length * 14)}s` }}>
      {[0, 1].map(copy => <div className="notice-news-group" key={copy} aria-hidden={copy === 1 ? true : undefined}>
        {feed.data.items.map(item => <Link key={item.id} tabIndex={copy === 1 ? -1 : undefined} to={`?notice=${item.notice.id}`} className={item.notice.unread ? 'is-unread' : ''}>
          <span>{item.school} · {item.department}</span>{item.notice.data.title}
          <small>{item.kind === 'updated' ? '内容更新' : item.kind === 'new' ? '新通知' : '补充发现'}</small>
        </Link>)}
      </div>)}
    </div></div>
    <button type="button" className="notice-news-pause" aria-pressed={paused} onClick={() => setPaused(value => !value)}>{paused ? '继续' : '暂停'}</button>
  </section>;
}

export default function FollowingPanel({ onSaved, onDirtyChange, onSubmitReady }: { onSaved?: () => void; onDirtyChange?: (dirty: boolean) => void; onSubmitReady?: (submit: () => Promise<boolean>) => void } = {}) {
  const [discovering, setDiscovering] = useState<number | null>(null);
  const cache = useQueryClient();
  const state = useQuery({ queryKey: ['notice-following'], queryFn: api.following, refetchInterval: 5000 });
  const [enabled, setEnabled] = useState(false);
  const [periodic, setPeriodic] = useState(false);
  const [year, setYear] = useState(new Date().getFullYear() + 1);
  const [targets, setTargets] = useState<api.FollowTarget[]>([blank(), blank(), blank()]);
  const revision = state.data?.revision;
  useEffect(() => {
    const data = state.data;
    if (data) {
      setEnabled(data.enabled); setPeriodic(data.periodic ?? false); setYear(data.entry_year);
      const rows = data.targets ?? [];
      setTargets((rows.length ? rows : [blank(), blank(), blank()]).map(t => ({ school: t.school, department: t.department, source_url: t.source_url || '' })));
    }
  }, [revision]);
  const progress = `${state.data?.last_attempt_at}-${state.data?.checked}-${state.data?.running}`;
  useEffect(() => {
    void cache.invalidateQueries({ queryKey: ['following-feed'] });
    void cache.invalidateQueries({ queryKey: ['notice-records'] });
  }, [progress, cache]);
  const check = useMutation({ mutationFn: api.checkFollowing, onSuccess: result => cache.setQueryData(['notice-following'], result) });
  const save = useMutation({
    mutationFn: () => api.saveFollowing({ expected_revision: state.data?.revision ?? 0, enabled, periodic: enabled && periodic, entry_year: year, targets }),
    onSuccess: result => { cache.setQueryData(['notice-following'], result); if (result.enabled) check.mutate(); onSaved?.(); },
  });
  const minimum = state.data?.targets?.length && state.data.targets.length < 3 ? 1 : 3;
  const complete = targets.filter(t => t.school.trim() && t.department.trim()).length;
  const busy = state.isPending || save.isPending || check.isPending || !!state.data?.running;
  const dirty = state.data && (enabled !== state.data.enabled || (enabled && periodic) !== !!state.data.periodic || year !== state.data.entry_year || JSON.stringify(targets) !== JSON.stringify((state.data.targets?.length ? state.data.targets : [blank(), blank(), blank()]).map(t => ({ school: t.school, department: t.department, source_url: t.source_url || '' }))));
  useLayoutEffect(() => { onDirtyChange?.(!!dirty); }, [!!dirty, onDirtyChange]);
  const [submitError, setSubmitError] = useState(false);
  useEffect(() => {
    onSubmitReady?.(async () => {
      if (!state.isSuccess) return false;
      if (!dirty) return true;
      if (complete < minimum || complete !== targets.length || !year) { setSubmitError(true); return false; }
      setSubmitError(false);
      try { await save.mutateAsync(); return true; } catch { return false; }
    });
  }, [onSubmitReady, state.isSuccess, dirty, complete, minimum, targets, year, save.mutateAsync]);
  const update = (index: number, key: keyof api.FollowTarget, value: string) => setTargets(rows => rows.map((row, i) => i === index ? { ...row, [key]: value } : row));
  return <section className="notice-following notice-search" aria-labelledby="following-title">
    <div className="notice-section-heading"><div><h2 id="following-title">关注高校与学院</h2><p className="notice-muted">输入 {minimum}–7 组学校和学院，可查找官网来源后保存。</p></div><span className="notice-following-count">{complete}/7</span></div>
    {state.isError ? <p role="alert">暂时无法读取关注设置。<button className="text-link" onClick={() => state.refetch()}>重试</button></p> : <>
      <fieldset disabled={busy}>
        <legend className="sr-only">设置关注院校</legend>
        <div className="notice-following-settings">
          <label>研究生入学年份<input type="number" min={2000} max={2100} value={year} onChange={e => setYear(Number(e.target.value))}/></label>
          <label className="notice-check"><input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)}/>启用登录时自动检查</label>
          <label className="notice-check"><input type="checkbox" disabled={!enabled} checked={enabled && periodic} onChange={e => setPeriodic(e.target.checked)}/>启用后台每日检查</label>
          <button className="button button--secondary" disabled={!!dirty || !state.data?.enabled} onClick={() => check.mutate()}>立即检查关注院校</button>
        </div>
        <div className="notice-following-targets">{targets.map((target, index) => <div className="notice-following-row" key={index}>
          <span>{index + 1}</span>
          <label>高校<input value={target.school} maxLength={80} placeholder="例如：华东理工大学" onChange={e => update(index, 'school', e.target.value)}/></label>
          <label>学院<input value={target.department} maxLength={80} placeholder="例如：化工学院" onChange={e => update(index, 'department', e.target.value)}/></label>
          <label>官网通知栏目（可选）<input type="url" value={target.source_url || ''} placeholder="https://…" onChange={e => update(index, 'source_url', e.target.value)}/></label>
          <button type="button" className="text-link" disabled={!target.school.trim() || !target.department.trim()} onClick={() => setDiscovering(discovering === index ? null : index)}>查找官网来源</button>
          {discovering === index && <div className="digest-school-discovery"><NoticeSearch key={target.school+' '+target.department} initial={target.school+' '+target.department+' 推免招生'} chooseSource canSave saving={false} onSave={source => { update(index, 'source_url', source.url); setDiscovering(null); }}/></div>}
          {targets.length > minimum && <button type="button" className="text-link notice-following-remove" onClick={() => setTargets(rows => rows.filter((_, i) => i !== index))}>移除</button>}
        </div>)}</div>
        <div className="notice-following-actions"><button type="button" className="text-link" disabled={targets.length >= 7} onClick={() => setTargets(rows => [...rows, blank()])}>+ 添加关注学校学院</button><button className="button button--primary" disabled={complete < minimum || complete !== targets.length || !year} onClick={() => save.mutate()}>保存关注设置</button>{!!dirty && <span className="notice-muted">尚未保存</span>}</div>
      </fieldset>
      {submitError && <p role="alert">请补全学校和学院，或暂时跳过。</p>}{save.isSuccess && <p className="notice-success" role="status">关注设置已保存。</p>}

      {state.data?.running && <p role="status">正在检查关注院校：已完成{state.data.checked ?? 0}/{state.data.targets?.length ?? 0}个，请稍候…</p>}
      {state.data?.last_attempt_at && <p className="notice-muted">上次检查：{date(state.data.last_attempt_at)}</p>}
      {state.data?.last_error && <p className="notice-error" role="alert">{api.message(state.data.last_error)}</p>}
      {!!state.data?.targets?.length && <ul className="notice-following-progress">{state.data.targets.map(target => <li key={target.id}>
        <strong>{target.school} · {target.department}</strong><span>上次成功：{date(target.last_success_at)}</span>
        {target.last_error && <span className="notice-error">{api.message(target.last_error)}</span>}
        {target.last_job_id && <Link to={`?job=${target.last_job_id}`}>查看检查详情</Link>}
      </li>)}</ul>}
      {(save.isError || check.isError) && <p role="alert">{api.message(save.error || check.error)}</p>}
    </>}
  </section>;
}
