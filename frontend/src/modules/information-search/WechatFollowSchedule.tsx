import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { errorMessage, request } from '../../shared/http';

export type ScheduledAccount = {id:string;label:string;platform:string;enabled:boolean;due:number|null;schedule?:{interval_minutes:number;time_of_day:string}|null;publisher_topics?:string[]};

export default function WechatFollowSchedule({follow}:{follow:ScheduledAccount}){
  const cache=useQueryClient();
  const [at,setAt]=useState(follow.schedule?.time_of_day||'12:00');
  const [minutes,setMinutes]=useState(String(follow.schedule?.interval_minutes||1440));
  const [preset,setPreset]=useState(['720','1440','10080'].includes(minutes)?minutes:'custom');
  const save=useMutation({
    mutationFn:()=>request('/information-search/follows/'+follow.id+'/schedule',{
      method:'PUT',body:JSON.stringify({interval_minutes:Number(minutes),time_of_day:at})}),
    onSuccess:()=>cache.invalidateQueries({queryKey:['information-follows']}),
  });
  return <details><summary>设置此公众号的推送时间</summary>
    <form className="wechat-live-form" onSubmit={e=>{e.preventDefault();save.mutate();}}>
      <label>此公众号的时刻（北京时间）<input required type="time" value={at} onChange={e=>{save.reset();setAt(e.target.value);}}/></label>
      <label>检查间隔<select value={preset} onChange={e=>{save.reset();setPreset(e.target.value);if(e.target.value!=='custom')setMinutes(e.target.value);}}>
        <option value="720">半天</option><option value="1440">一天</option><option value="10080">一周</option><option value="custom">自定义</option>
      </select></label>
      {preset==='custom'&&<label>自定义间隔（分钟）<input required type="number" min="1" max="525600" step="1" value={minutes} onChange={e=>{save.reset();setMinutes(e.target.value);}}/></label>}
      <button className="button" disabled={save.isPending}>保存此公众号设置</button>
    </form>
    {follow.enabled&&follow.due!=null&&<p>下次检查（北京时间） <time dateTime={new Date(follow.due*1000).toISOString()}>{new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',dateStyle:'medium',timeStyle:'short'}).format(new Date(follow.due*1000))}</time></p>}
    {save.isError&&<p role="alert">{errorMessage(save.error)}</p>}
    {save.isSuccess&&<p role="status">已保存此公众号设置。</p>}
  </details>;
}
