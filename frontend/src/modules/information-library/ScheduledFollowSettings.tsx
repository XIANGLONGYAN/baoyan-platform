import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import { useAuth } from '../accounts/AuthProvider';
import type { components } from '../information-messages/api.generated';
import './scheduled-follow.css';

const labels = { web: '公开网页', zhihu: '知乎', xiaohongshu: '小红书', diandian: '小红书点点' } as const;
type Row = components['schemas']['Status'];
type Result = Omit<components['schemas']['State'],'channels'> & {channels:Row[]};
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
  const [scopeText, setScopeText] = useState((row.scopes ?? []).map(s => [s.school, s.department].filter(Boolean).join('，')).join('\n'));
  const [validation, setValidation] = useState('');
  const [value, setValue] = useState(String(row.interval_value));
  const [timeOfDay,setTimeOfDay]=useState(row.time_of_day||'12:00');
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
    const scopes = scopeText.split(/\n/).filter(line => line.trim()).map(line => {
      const [school, ...units] = line.split(/[,，]/).map(value => value.trim());
      return {school, department: units.join('，')};
    });
    if (scopes.length > 12 || scopes.some(scope => !scope.school || scope.school.length > 100 || scope.department.length > 100)) {
      setValidation('每行填写学校和可选学院，最多12行，每项最多100字。');
      return;
    }
    mutation.mutate({ enabled, keywords: terms,time_of_day:timeOfDay,scopes:scopes.length ? scopes : null,
      interval_value: Number(value), interval_unit: unit });
  }}>
    <h3>{labels[row.channel]}</h3>
    {row.enabled&&row.due!=null&&<p>下次执行（北京时间） <time dateTime={new Date(row.due*1000).toISOString()}>{new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',dateStyle:'medium',timeStyle:'short'}).format(new Date(row.due*1000))}</time></p>}
    <fieldset disabled={mutation.isPending}>
      <label>推送时刻（北京时间）<input type="time" required value={timeOfDay} onChange={e=>setTimeOfDay(e.target.value)}/></label>
      <label>学校与学院<textarea value={scopeText} placeholder={'留空使用已关注的院校，或每行填写学校，学院'} onChange={e=>setScopeText(e.target.value)}/></label>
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
    {mutation.isError && <p role="alert">{(mutation.error instanceof ApiError && mutation.error.code === 'SCHOOL_SCOPE_REQUIRED' ? '请填写学校或先关注院校。' : errorMessage(mutation.error))}</p>}
    {mutation.isSuccess && <p role="status">已保存</p>}
  </form>;
}

export default function ScheduledFollowSettings() {
  const { user } = useAuth();
  const key = ['scheduled-follow', user?.id];
  const cache = useQueryClient();
  const [channel, setChannel] = useState<Channel>('zhihu');
  const [instruction,setInstruction]=useState('');
  const create=useMutation({
    mutationFn:(text:string)=>request<Result>(endpoint+'/instruction',{method:'POST',expectedUser:user?.id,body:JSON.stringify({instruction:text,selected_channel:channel})}),
    onSuccess:async state=>{
      await cache.cancelQueries({queryKey:key,exact:true});
      cache.setQueryData(key,state);
      const updated=state.channels.find(row=>row.enabled&&JSON.stringify(row)!==JSON.stringify(query.data?.channels.find(old=>old.channel===row.channel)));
      if(updated)setChannel(updated.channel);
      setInstruction('');
    },
    retry:false,
  });
  const query = useQuery({ queryKey: key, queryFn: () => request<Result>(endpoint,{expectedUser:user?.id}) });
  const items = query.data?.items.filter(item => item.channel === channel) ?? [];
  return <section className="scheduled-manager">
    <form className="wechat-live-form" onSubmit={e=>{e.preventDefault();if(instruction.trim()&&!create.isPending)create.mutate(instruction.trim());}}>
      <label>用一句话设置定时任务<input value={instruction} disabled={create.isPending} onChange={e=>{create.reset();setInstruction(e.target.value);}}
        placeholder="例如：每天中午推送复旦大学研究生院的推免通知"/></label>
      <button className="button button--primary" disabled={create.isPending||!instruction.trim()}>{create.isPending?'正在设置…':'创建或更新任务'}</button>
      <small>新任务默认在北京时间12:00推送。未指定来源时使用当前选中的来源。</small>
            {create.isError&&<p role="alert">{create.error instanceof ApiError && create.error.code==='WATCH_RULE_CHANGED'
        ? '这项规则刚被修改，请刷新后重试。'
        : create.error instanceof ApiError && create.error.code==='SCHOOL_SCOPE_REQUIRED'
          ? '请在指令中填写学校，或先关注院校。'
          : create.error instanceof ApiError && ['WATCH_INSTRUCTION_INVALID','WATCH_INSTRUCTION_UNSUPPORTED'].includes(create.error.code??'')
            ? '请说明关注主题，并使用固定的时间间隔。' : errorMessage(create.error)}</p>}
      {create.isSuccess&&<p role="status">定时任务已保存。</p>}
    </form>
    {query.isPending ? <p role="status">正在读取定时关注…</p>
      : query.isError ? <p role="alert">{errorMessage(query.error)} <button type="button" onClick={() => void query.refetch()}>重试</button></p>
      : <>
        <p className="scheduled-scopes">关注院校与学院 · {query.data.scopes.map(scope => [scope.school,scope.department].filter(Boolean).join(' · ')).join('、') || '尚未设置'}</p>
        <div className="scheduled-tabs" role="group" aria-label="选择来源">{(Object.keys(labels) as Channel[]).map(id =>
          <button key={id} type="button" className="button button--secondary" aria-pressed={channel===id} onClick={() => setChannel(id)}>{labels[id]}</button>)}</div>
        {query.data.channels.map(row => <div key={row.channel} hidden={row.channel !== channel}>
          <SourceForm key={JSON.stringify([row.enabled,row.keywords,row.interval_value,row.interval_unit,row.time_of_day,row.scopes])} row={row} save={async body => {
            await request<Result>(endpoint + '/' + row.channel, { method:'PUT', expectedUser:user?.id, body: JSON.stringify(body) });
            await cache.invalidateQueries({ queryKey:key });
          }} />
        </div>)}
        <section className="scheduled-results"><h3>最近推送</h3>
          {items.length > 0 ? <ul>{items.map(item => <li key={item.url}><a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a> <small>收录于 {formatDate(new Date(item.received * 1000).toISOString())}</small></li>)}</ul>
            : <p>暂无{labels[channel]}推送。启用后首次检查记录已有内容，后续推送新匹配的结果。</p>}
        </section>
      </>}
  </section>;
}
