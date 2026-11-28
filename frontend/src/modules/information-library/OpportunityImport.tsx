import { useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { request } from '../../shared/http';
import * as apps from '../applications/api';
export default function OpportunityImport({title,url,excerpt}:{title:string;url:string;excerpt:string}) {
 const [open,setOpen]=useState(false),[school,setSchool]=useState(''),[department,setDepartment]=useState(''),[confirmed,setConfirmed]=useState(false);
 const [cycle, setCycle] = useState(title.includes('夏令营') ? '夏令营' : title.includes('推免') ? '预推免' : '其他');
 const cache=useQueryClient();
 const save=useMutation({mutationFn:()=>request<apps.Project>('/applications/projects/from-message',{method:'POST',body:JSON.stringify({confirmed:true,request_id:crypto.randomUUID(),data:{...apps.blank(),school,department,cycle,program:title.slice(0,160),source_url:url,notes:'公众号机会，已由本人核对原文。\n'+excerpt.slice(0,1500)}})}),onSuccess:()=>{void cache.invalidateQueries({queryKey:['applications']});}});
 if(!/(报名|申请|招生|夏令营|推免|预推免)/.test(title)||/(回顾|回顾总结|经验|攻略|祝贺|录取喜报)/.test(title)) return null;
 return <><button className="button button--secondary" onClick={()=>setOpen(true)}>加入申请</button><Dialog open={open} onClose={()=>setOpen(false)} title="核对机会后加入申请">{save.isSuccess?<p role="status">已保存到本人申请工作台。<Link to="/applications">查看申请</Link></p>:<form onSubmit={e=>{e.preventDefault();save.mutate();}}><p>{title}</p><a href={url} target="_blank" rel="noreferrer">打开公众号原文核对</a><p>请核对招生年份、当前是否开放以及申请资格。普通资讯无需加入申请。</p><label>学校<input required maxLength={160} value={school} onChange={e=>setSchool(e.target.value)}/></label><label>学院<input maxLength={160} value={department} onChange={e=>setDepartment(e.target.value)}/></label><label>申请阶段<select value={cycle} onChange={e=>setCycle(e.target.value)}>{["夏令营","预推免","正式推免","其他"].map(value=><option key={value} value={value}>{value}</option>)}</select></label><label><input type="checkbox" required checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>我已核对原文，确认这是本人要跟进的申请机会</label>{save.isError&&<p role="alert">{apps.message(save.error)}</p>}<button disabled={save.isPending||!confirmed} className="button">{save.isPending?'正在保存…':'确认加入申请'}</button></form>}</Dialog></>;
}
