import { useEffect, useLayoutEffect, useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as api from './api';

const blank = (): api.FollowTarget => ({ school: '', department: '', source_url: '' });
const sameUnit = (left: api.FollowTarget, right: api.FollowTarget) =>
  left.school.trim() === right.school.trim() && left.department.trim() === right.department.trim();
const unitLabel = (target: api.FollowTarget) => [target.school, target.department].filter(Boolean).join(' · ');
const date = (value?: string | null) => value ? new Date(value).toLocaleString('zh-CN') : '尚未完成首次检查';
const intervalPreset = (value: number) => [720, 1440, 10080].includes(value) ? String(value) : 'custom';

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

export default function FollowingPanel({ onSaved, onDirtyChange, onSubmitReady, prepareSchedule = false }: {
  onSaved?: () => void;
  onDirtyChange?: (dirty: boolean) => void;
  onSubmitReady?: (submit: () => Promise<boolean>) => void;
  prepareSchedule?: boolean;
} = {}) {
  const cache = useQueryClient();
  const state = useQuery({ queryKey: ['notice-following'], queryFn: api.following, refetchInterval: 5000 });
  const [enabled, setEnabled] = useState(false);
  const [periodic, setPeriodic] = useState(false);
  const [officialOnly, setOfficialOnly] = useState(false);
  const options = useQuery({
    queryKey: ['notice-official-options'], queryFn: api.officialOptions,
    enabled: state.isSuccess && ((enabled && periodic) || officialOnly), retry: false,
  });
  const directories = Array.isArray(options.data) ? options.data : [];
  const [time, setTime] = useState('12:00');
  const [minutes, setMinutes] = useState('1440');
  const [preset, setPreset] = useState('1440');
  const [year, setYear] = useState(new Date().getFullYear() + 1);
  const [targets, setTargets] = useState<api.FollowTarget[]>([blank(), blank(), blank()]);
  const revision = state.data?.revision;
  useEffect(() => {
    const data = state.data;
    if (data) {
      // The schedule shortcut opens an editable draft. Nothing runs until save.
      setEnabled(prepareSchedule || data.enabled);
      setPeriodic(prepareSchedule || !!data.periodic);
      setOfficialOnly(!!data.official_only);
      setYear(data.entry_year);
      setTime(data.schedule?.time_of_day || '12:00');
      setMinutes(String(data.schedule?.interval_minutes ?? 1440));
      setPreset(intervalPreset(data.schedule?.interval_minutes ?? 1440));
      const rows = data.targets ?? [];
      setTargets((rows.length ? rows : [blank(), blank(), blank()]).map(t => ({ school: t.school, department: t.department, source_url: t.source_url || '' })));
    }
  }, [revision, prepareSchedule]);
  const progress = `${state.data?.last_attempt_at}-${state.data?.checked}-${state.data?.running}`;
  useEffect(() => {
    void cache.invalidateQueries({ queryKey: ['following-feed'] });
    void cache.invalidateQueries({ queryKey: ['notice-records'] });
  }, [progress, cache]);
  const check = useMutation({ mutationFn: api.checkFollowing, onSuccess: result => cache.setQueryData(['notice-following'], result) });
  const save = useMutation({
    mutationFn: () => api.saveFollowing({ expected_revision: state.data?.revision ?? 0, enabled, periodic: enabled && periodic,
      ...(enabled && periodic ? { schedule: { time_of_day: time, interval_minutes: Number(minutes) } } : {}),
      official_only: officialOnly, entry_year: year, targets }),
    onSuccess: result => {
      cache.setQueryData(['notice-following'], result);
      if (result.enabled && !result.running && !result.last_attempt_at && !result.official_only) check.mutate();
      onSaved?.();
    },
  });
  const minimum = state.data?.targets?.length && state.data.targets.length < 3 ? 1 : 3;
  const complete = targets.filter(t => t.school.trim() && t.department.trim()).length;
  const duplicate = targets.some((target, i) => target.school.trim() && target.department.trim()
    && targets.slice(0, i).some(other => sameUnit(target, other)));
  const canPause = state.data?.official_only && (!enabled || (state.data.periodic && !periodic))
    && state.data.entry_year === year && targets.every(t => state.data.targets?.some(old =>
      sameUnit(t, old) && (old.source_url || '') === (t.source_url || '')));
  const directoryIndex = (target: api.FollowTarget) => target.source_url ? -1 :
    directories.findIndex(choice => choice.school === target.school && choice.department === target.department);
  const unsupported = officialOnly && !canPause && targets.some(target =>
    (target.school || target.department || target.source_url) && directoryIndex(target) < 0);
  const busy = state.isPending || save.isPending || check.isPending || !!state.data?.running;
  const invalidSchedule = enabled && periodic && (!time || !Number.isInteger(Number(minutes)) || Number(minutes) < 10 || Number(minutes) > 525600);
  const changedSchedule = enabled && periodic && (time !== (state.data?.schedule?.time_of_day ?? '12:00') || Number(minutes) !== (state.data?.schedule?.interval_minutes ?? 1440));
  const invalid = invalidSchedule || unsupported || duplicate || complete < minimum ||
    complete !== targets.length || !Number.isInteger(year) || year < 2000 || year > 2100;
  const dirty = state.data && (changedSchedule || enabled !== state.data.enabled ||
    officialOnly !== !!state.data.official_only || (enabled && periodic) !== !!state.data.periodic ||
    year !== state.data.entry_year || JSON.stringify(targets) !== JSON.stringify(
      (state.data.targets?.length ? state.data.targets : [blank(), blank(), blank()]).map(t =>
        ({ school: t.school, department: t.department, source_url: t.source_url || '' }))));
  useLayoutEffect(() => { onDirtyChange?.(!!dirty); }, [!!dirty, onDirtyChange]);
  const [submitError, setSubmitError] = useState(false);
  useEffect(() => {
    onSubmitReady?.(async () => {
      if (!state.isSuccess) return false;
      if (!dirty) return true;
      if (busy || invalid) { setSubmitError(true); return false; }
      setSubmitError(false);
      try { await save.mutateAsync(); return true; } catch { return false; }
    });
  }, [onSubmitReady, state.isSuccess, dirty, busy, invalid, save.mutateAsync]);
  const update = (index: number, key: keyof api.FollowTarget, value: string) => setTargets(rows => rows.map((row, i) => i === index ? { ...row, [key]: value } : row));
  return <section className="notice-following notice-search" aria-labelledby="following-title">
    <div className="notice-section-heading"><div><h2 id="following-title">关注高校与学院</h2><p className="notice-muted">请选择 {minimum}–7 组学校和学院。</p></div><span className="notice-following-count">{complete}/7</span></div>
    {state.isError ? <p role="alert">暂时无法读取关注设置。<button className="text-link" onClick={() => state.refetch()}>重试</button></p> : <>
      <fieldset disabled={busy}>
        <legend className="sr-only">设置关注院校</legend>
        <div className="notice-following-settings">
          <label>研究生入学年份<input type="number" min={2000} max={2100} value={year} onChange={e => setYear(Number(e.target.value))}/></label>
          <label className="notice-check"><input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)}/>启用登录时自动检查</label>
          <label className="notice-check"><input type="checkbox" checked={enabled && periodic} onChange={e => {setPeriodic(e.target.checked); if (e.target.checked) setEnabled(true);}}/>定时检查官网</label>
          <button className="button button--secondary" disabled={!!dirty || !state.data?.enabled} onClick={() => check.mutate()}>立即检查关注院校</button>
        </div>
        {enabled && periodic && <div className="notice-following-settings notice-clock">
          <label>检查时间（北京时间）<input required type="time" value={time} onChange={e => setTime(e.target.value)}/></label>
          <label>检查间隔<select value={preset} onChange={e => {
            setPreset(e.target.value);
            if (e.target.value !== 'custom') setMinutes(e.target.value);
          }}><option value="720">半天</option><option value="1440">一天</option><option value="10080">一周</option><option value="custom">自定义</option></select></label>
          {preset === 'custom' && <label>自定义间隔（分钟）<input type="number" min="10" max="525600" step="1" required value={minutes} onChange={e => setMinutes(e.target.value)}/></label>}
          {invalidSchedule && <span role="alert">请选择时间，间隔为 10 至 525600 整分钟。</span>}
          {prepareSchedule && !state.data?.periodic && <small>保存后开启定时检查。</small>}
          {!dirty && !state.data?.schedule && <small>当前按上次检查时间顺延一天，保存后按设定时间执行。</small>}
          {!dirty && state.data?.next_check_at && <small>下次检查 <time dateTime={state.data.next_check_at}>{new Date(state.data.next_check_at).toLocaleString('zh-CN', { timeZone:'Asia/Shanghai', month:'numeric', day:'numeric', hour:'2-digit', minute:'2-digit' })}</time></small>}
        </div>}
        {(officialOnly || (enabled && periodic && directories.length >= minimum)) && <div className="notice-directory-switch">
          <label className="notice-check"><input type="checkbox" checked={officialOnly}
            onChange={e => setOfficialOnly(e.target.checked)} />只收官网更新</label>
          {officialOnly && <small>首次记录当前公告，之后推送新公告的标题和原文链接。</small>}
        </div>}
        {officialOnly && options.isError && <p role="alert">栏目读取失败。<button type="button" className="text-link" onClick={() => void options.refetch()}>重试</button></p>}
        {unsupported && !options.isFetching && !options.isError && <p role="alert">部分院校暂无对应栏目，请重新选择或关闭“只收官网更新”。</p>}
        <div className="notice-following-targets">{targets.map((target, index) => officialOnly
          ? <div className="notice-directory-choice" key={index}>
              <label><span>院校 {index + 1}</span>
                <select value={directoryIndex(target)} onChange={e => {
                  const choice = directories[Number(e.target.value)];
                  if (choice) setTargets(rows => rows.map((row, i) => i === index ? { ...choice } : row));
                }}>
                  <option value={-1} disabled>{unitLabel(target) || '选择学校和学院'}</option>
                  {directories.map((choice, n) => <option key={unitLabel(choice)} value={n}
                    disabled={targets.some((row, i) => i !== index && sameUnit(row, choice))}>{unitLabel(choice)}</option>)}
                </select>
              </label>
              {targets.length > minimum && <button type="button" className="text-link" onClick={() => setTargets(rows => rows.filter((_, i) => i !== index))}>移除</button>}
            </div>
          : <div className="notice-following-row" key={index}>
          <span>{index + 1}</span>
          <label>高校<input value={target.school} maxLength={80} placeholder="例如：华东理工大学" onChange={e => update(index, 'school', e.target.value)}/></label>
          <label>学院<input value={target.department} maxLength={80} placeholder="例如：化工学院" onChange={e => update(index, 'department', e.target.value)}/></label>
          <label>官网通知栏目（可选）<input type="url" value={target.source_url || ''} placeholder="https://…" onChange={e => update(index, 'source_url', e.target.value)}/></label>
          {targets.length > minimum && <button type="button" className="text-link notice-following-remove" onClick={() => setTargets(rows => rows.filter((_, i) => i !== index))}>移除</button>}
        </div>)}</div>
        {duplicate && <p role="alert">已选择相同的学校和学院，请更换其中一项。</p>}
        <div className="notice-following-actions">
          <button type="button" className="text-link" disabled={targets.length >= 7 || (officialOnly && targets.length >= directories.length)}
            onClick={() => setTargets(rows => [...rows, blank()])}>+ 添加关注学校学院</button>
          <button type="button" className="button button--primary" disabled={invalid} onClick={() => save.mutate()}>保存关注设置</button>
          {!!dirty && <span className="notice-muted">尚未保存</span>}
        </div>
      </fieldset>
      {submitError && invalid && !unsupported && !duplicate && !invalidSchedule && <p role="alert">请补全年份、学校和学院。</p>}
      {save.isSuccess && !dirty && <p className="notice-success" role="status">关注设置已保存。</p>}

      {state.data?.running && <p role="status">正在检查关注院校：已完成{state.data.checked ?? 0}/{state.data.targets?.length ?? 0}个，请稍候…</p>}
      {state.data?.last_attempt_at && <p className="notice-muted">上次检查：{date(state.data.last_attempt_at)}</p>}
      {state.data?.last_error && <p className="notice-error" role="alert">{state.data.last_error === 'MODEL_RATE_LIMITED' && state.data.enabled
        ? '服务繁忙，定时检查会按原计划继续。' : api.message(state.data.last_error)}</p>}
      {!!state.data?.targets?.length && <ul className="notice-following-progress">{state.data.targets.map(target => <li key={target.id}>
        <strong>{target.school} · {target.department}</strong><span>上次成功：{date(target.last_success_at)}</span>
        {target.last_error && <span className="notice-error">{api.message(target.last_error)}</span>}
        {target.last_job_id && <Link to={`?job=${target.last_job_id}`}>查看检查详情</Link>}
      </li>)}</ul>}
      {(save.isError || check.isError) && <p role="alert">{api.message(save.error || check.error)}</p>}
    </>}
  </section>;
}
