import { useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import { useAuth } from '../accounts/AuthProvider';
import type { components } from '../information-messages/api.generated';
import './scheduled-follow.css';

const labels = { web: '公开网页', wechat: '微信公众号', zhihu: '知乎', xiaohongshu: '小红书', diandian: '小红书点点' } as const;
type Row = components['schemas']['Status'];
type Result = components['schemas']['State'];
type Settings = components['schemas']['Rule'];
type Channel = Row['channel'];
type Unit = Settings['interval_unit'];
const endpoint = '/information-messages/scheduled';
const units: Record<Unit, [string, number]> = { minute: ['分钟', 1], hour: ['小时', 60], day: ['天', 1440], week: ['周', 10080] };
const presets = { half: [12, 'hour'], day: [1, 'day'], week: [1, 'week'] } as const;
type Preset = keyof typeof presets | 'custom';

function SourceForm({ row, save }: { row: Row; save: (settings: Settings) => Promise<void> }) {
  const [keywords, setKeywords] = useState((row.keywords ?? []).join('，'));
  const [enabled, setEnabled] = useState(row.enabled);
  const [validation, setValidation] = useState('');
  const [value, setValue] = useState(String(row.interval_value));
  const [unit, setUnit] = useState<Unit>(row.interval_unit);
  const [preset, setPreset] = useState<Preset>(() => {
    for (const key of Object.keys(presets) as (keyof typeof presets)[]) {
      if (presets[key][0] === row.interval_value && presets[key][1] === row.interval_unit) return key;
    }
    return 'custom';
  });
  const mutation = useMutation({ mutationFn: save });
  function changePreset(next: Preset) {
    setPreset(next);
    if (next !== 'custom') {
      setValue(String(presets[next][0]));
      setUnit(presets[next][1]);
    }
  }
  return <form className="scheduled-source" onChange={() => { mutation.reset(); setValidation(''); }} onSubmit={event => {
    event.preventDefault();
    const terms = [...new Set(keywords.split(/[,，、\n]/).map(word => word.trim()).filter(Boolean))];
    if (enabled && !terms.length) {
      setValidation('启用推送前，请填写至少一个关键词。');
      return;
    }
    if (terms.length > 12 || terms.some(word => Array.from(word).length > 40)) {
      setValidation('最多可设置12个关键词，每个最多40字。');
      return;
    }
    mutation.mutate({ enabled, keywords: terms,
      interval_value: Number(value), interval_unit: unit });
  }}>
    <h3>{labels[row.channel]}</h3>
    <fieldset disabled={mutation.isPending}>
      <label>关键词<input value={keywords} placeholder="多个关键词用逗号分隔" onChange={event => setKeywords(event.target.value)} /></label>
      <label>推送间隔<select value={preset} onChange={event => changePreset(event.target.value as Preset)}>
        <option value="half">半天</option><option value="day">一天</option><option value="week">一周</option><option value="custom">自定义</option>
      </select></label>
      {preset === 'custom' && <>
        <label>间隔数值<input type="number" min="1" max={Math.floor(525600 / units[unit][1])} step="1" required value={value}
          onChange={event => setValue(event.target.value)} /></label>
        <label>间隔单位<select value={unit} onChange={event => setUnit(event.target.value as Unit)}>
          {Object.entries(units).map(([key,[label]]) => <option value={key} key={key}>{label}</option>)}
        </select></label>
      </>}
      <label className="scheduled-enable"><input type="checkbox" checked={enabled} onChange={event => setEnabled(event.target.checked)} />启用推送</label>
      <button type="submit" className="button button--secondary">{mutation.isPending ? '正在保存…' : '保存设置'}</button>
    </fieldset>
    {validation && <p role="alert">{validation}</p>}
    {row.channel === 'diandian' && row.enabled && row.error && <p role="status">{
      row.error === 'DIANDIAN_LOGIN_REQUIRED' ? '点点待授权。使用本账号连接小红书后，下一轮将重新检查。' :
      row.error === 'DIANDIAN_VERIFICATION_REQUIRED' ? '点点需要本人完成平台验证。' :
      row.error === 'DIANDIAN_NETWORK_RESTRICTED' ? '点点限制了当前网络，本轮未能检索。' :
      row.error === 'DIANDIAN_NOT_CONFIGURED' ? '点点检索服务待配置。' :
      row.error === 'DIANDIAN_BUSY' ? '点点会话占用中，等待下次检查。' : '本轮点点检索未完成。'
    }</p>}
    {mutation.isError && <p role="alert">{(mutation.error instanceof ApiError && mutation.error.code === 'SCHOOL_SCOPE_REQUIRED' ? '请先在顶部管理关注中添加院校或学院。' : errorMessage(mutation.error))}</p>}
    {mutation.isSuccess && <p role="status">已保存</p>}
  </form>;
}

export default function ScheduledFollowSettings() {
  const { user } = useAuth();
  const key = ['scheduled-follow', user?.id];
  const cache = useQueryClient();
  const [channel, setChannel] = useState<Channel>('web');
  const query = useQuery({ queryKey: key, queryFn: () => request<Result>(endpoint) });
  const items = query.data?.items.filter(item => item.channel === channel) ?? [];
  return <section className="scheduled-manager">
    {query.isPending ? <p role="status">正在读取定时关注…</p>
      : query.isError ? <p role="alert">{errorMessage(query.error)} <button type="button" onClick={() => void query.refetch()}>重试</button></p>
      : <>
        <p className="scheduled-scopes">关注院校与学院 · {query.data.scopes.map(scope => [scope.school,scope.department].filter(Boolean).join(' · ')).join('、') || '尚未设置'}</p>
        <div className="scheduled-tabs" role="group" aria-label="选择来源">{(Object.keys(labels) as Channel[]).map(id =>
          <button key={id} type="button" className="button button--secondary" aria-pressed={channel===id} onClick={() => setChannel(id)}>{labels[id]}</button>)}</div>
        {query.data.channels.map(row => <div key={row.channel} hidden={row.channel !== channel}>
          <SourceForm row={row} save={async body => {
            await request<Result>(endpoint + '/' + row.channel, { method:'PUT', body: JSON.stringify(body) });
            await cache.invalidateQueries({ queryKey:key });
          }} />
        </div>)}
        <section className="scheduled-results"><h3>最近推送</h3>
          {items.length > 0 ? <ul>{items.map(item => <li key={item.url}><a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a> <small>收录于 {formatDate(new Date(item.received * 1000).toISOString())}</small></li>)}</ul>
            : <p>暂无{labels[channel]}推送。启用后首次检查记录已有内容，后续推送新匹配的结果。</p>}
        </section>
      </>}
    <Link className="button button--secondary scheduled-mentors" to="/mentor-library">查阅导师库</Link>
  </section>;
}
