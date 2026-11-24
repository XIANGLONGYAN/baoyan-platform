import {useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Link,useNavigate} from 'react-router';
import * as api from './api';
import {materials,versions} from '../materials/api';
import {project,date} from '../applications/api';

export default function PracticeStart({application}:{application:string|null}) {
  const [goal,setGoal]=useState<api.GuidedInput['goal']|null>(null);
  const [medium,setMedium]=useState<api.GuidedInput['medium']>('text');
  const [choice,setChoice]=useState('');
  const [revision,setRevision]=useState(0);
  const request=useRef({key:'',id:''});
  const cache=useQueryClient(), navigate=useNavigate();
  const app=useQuery({queryKey:['application',application],queryFn:()=>project(application!),enabled:!!application});
  const docs=useQuery({queryKey:['materials'],queryFn:materials});
  const resumes=docs.data?.filter(d=>d.kind==='resume') ?? [];
  const bound=app.data?.material_refs.find(r=>resumes.some(d=>d.id===r.material_id));
  const selected=choice || bound?.material_id || resumes[0]?.id || '';
  const history=useQuery({queryKey:['practice-resume-versions',selected],queryFn:()=>versions(selected),enabled:!!selected});
  const pinned=revision || (bound?.material_id===selected ? bound?.revision : 0) || history.data?.[0]?.revision || 0;
  const ready=useQuery({queryKey:['interview-capabilities'],queryFn:api.capabilities});
  const create=useMutation({mutationFn:()=>{
    if (!goal) throw Error('missing goal');
    const input={application_id:app.data?.id,application_revision:app.data?.revision,
      material_id:selected,material_revision:pinned,goal,medium};
    const key=JSON.stringify(input);
    if (request.current.key!==key) request.current={key,id:crypto.randomUUID()};
    return api.startGuided({...input,request_id:request.current.id});
  },onSuccess:item=>{
    cache.setQueryData(['interview-session',item.id],item);
    void cache.invalidateQueries({queryKey:['interview-sessions']});
    navigate('/interview?session='+item.id);
  }});
  if(application && !app.data) return <p role="status">{app.isError?'无法读取这份申请。':'正在读取申请…'} <Link to="/applications">返回申请列表</Link></p>;
  return <div className="page-narrow practice-start"><h1>今天想练什么？</h1>
    {app.data && <section className="practice-target"><Link to={'/applications?project='+app.data.id}>{[app.data.data.school,app.data.data.department,app.data.data.program].filter(Boolean).join(' · ')}</Link>
      <p>面试时间（北京） {date(app.data.data.interview_at)}</p></section>}
    <div className="practice-goals">{([['resume','针对简历练 3 题','从一段简历经历出发，练清个人贡献、方法和依据。'],['full','完整模拟一场','6 道题，依次练习自我介绍、科研、专业基础、研究设计、反思和反问。']] as const).map(([id,title,description])=>
      <button type="button" key={id} disabled={create.isPending} aria-pressed={goal===id} onClick={()=>setGoal(id)}><strong>{title}</strong><span>{description}</span></button>)}</div>
    {goal && <fieldset className="practice-options" disabled={create.isPending}><legend>选择练习方式</legend>
      <label><input type="radio" name="medium" checked={medium==='text'} onChange={()=>setMedium('text')}/>文字面试</label>
      <label><input type="radio" name="medium" checked={medium==='video'} onChange={()=>setMedium('video')}/>视频面试</label>
      {docs.isError?<button onClick={()=>docs.refetch()}>重新读取简历</button>:docs.isPending?<p>正在读取简历…</p>:!resumes.length?<p>材料工作台里还没有学术简历。<Link to="/materials">准备简历</Link></p>:<>
        <label>使用的简历<select value={selected} onChange={e=>{setChoice(e.target.value);setRevision(0);}}>{resumes.map(d=><option key={d.id} value={d.id}>{d.title}</option>)}</select></label>
        <label>简历版本<select value={pinned} onChange={e=>setRevision(Number(e.target.value))}>{history.data?.map(d=><option key={d.revision} value={d.revision}>v{d.revision} · {d.title}</option>)}</select></label>
        {history.isError && <button onClick={()=>history.refetch()}>重新读取版本</button>}
        <button className="button button--primary" disabled={!ready.data?.ready || !history.data?.some(d=>d.revision===pinned) || !!app.data?.data.archived} onClick={()=>create.mutate()}>确认简历，开始练习</button></>}
      {ready.data?.ready===false && <p>当前环境尚未配置面试模型。</p>}
      {ready.isError && <button onClick={()=>ready.refetch()}>重新检查模型连接</button>}
      {create.isError && <p role="alert">{api.message(create.error)}</p>}
    </fieldset>}
    <div className="practice-links"><Link to="?view=preparation">题库与专项练习</Link><Link to="?view=advanced">练习记录与其他设置</Link></div>
  </div>;
}
