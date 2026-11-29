import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play, Send } from 'lucide-react';
import { materials } from '../materials/api';
import * as api from './api';
import './interview.css';
import QuestionBank from './QuestionBank';

const teachers = [['broad', '广泛面试（不指定具体老师）'], ['advisor', '导师/教授方向']] as const;

function AnswerForm({session,onSaved}:{session:api.Session;onSaved:(s:api.Session)=>void}) {
 const round=session.rounds[session.rounds.length-1];
 const [text,setText]=useState('');
 const mutation=useMutation({mutationFn:()=>api.answer(session.id,{request_id:crypto.randomUUID(),expected_revision:session.revision,question_number:round.number,text}),onSuccess:onSaved});
 return <form className="interview-answer-form" onSubmit={e=>{e.preventDefault();mutation.mutate()}}><label>你的回答<textarea autoFocus rows={8} required value={text} onChange={e=>setText(e.target.value)} placeholder="直接回答当前问题。"/></label><div className="interview-submit"><span>{text.length} / 8000</span><button className="button button--primary" disabled={mutation.isPending||!text.trim()}><Send size={15}/>{mutation.isPending?'正在保存…':'提交回答，进入下一题'}</button></div></form>;
}

function SessionView({id}:{id:string}) {
 const cache=useQueryClient();
 const query=useQuery({queryKey:['interview-session',id],queryFn:()=>api.session(id),refetchInterval:q=>api.active(q.state.data)?1800:false});
 const record=query.data;
 if(query.isPending)return <p role="status">正在准备第一题…</p>;
 if(query.isError||!record)return <p role="alert">练习读取失败。<Link to="/interview">返回配置</Link></p>;
 const last=record.rounds[record.rounds.length-1];
 return <section className="interview-session"><div className="interview-section-heading"><div><h2>{api.tracks[record.request.track||'comprehensive']}</h2><p className="interview-muted">第 {record.rounds.length} / {record.request.max_questions} 题</p></div><Link className="text-link" to="/interview">退出本轮</Link></div>{record.status==='queued'||record.status==='generating'?<p role="status">正在生成第一题…</p>:last&&<article className="interview-first-question"><p className="interview-muted">当前问题</p><h1>{last.question.prompt}</h1><p>{last.question.purpose}</p>{last.answer===null&&record.status==='ready'&&<AnswerForm session={record} onSaved={s=>cache.setQueryData(['interview-session',s.id],s)}/>}</article>}</section>;
}

export default function InterviewPage() {
 const [params,setParams]=useSearchParams();
 const selected=params.get('session')||'';
 const [track,setTrack]=useState<api.Track>('comprehensive');
 const [teacher,setTeacher]=useState('broad');
 const [teacherName,setTeacherName]=useState('');
 const [target,setTarget]=useState('');
 const [medium,setMedium]=useState<'text'|'video'>('text');
 const [questions,setQuestions]=useState(3);
 const [material,setMaterial]=useState('');
 const docs=useQuery({queryKey:['materials'],queryFn:materials});
 const ready=useQuery({queryKey:['interview-capabilities'],queryFn:api.capabilities});
 const pending=useRef<{key:string;id:string}>({key:'',id:''});
 const start=useMutation({mutationFn:api.start,onSuccess:item=>setParams({session:item.id})});
 if(selected)return <div className="interview-page"><Link className="back-link" to="/interview">← 返回面试配置</Link><SessionView id={selected}/></div>;
 if(params.get('view')==='preparation')return <div className="interview-page"><QuestionBank tabs={<Link to="/interview">返回面试配置</Link>}/></div>;
 const resumes=docs.data?.filter(d=>d.kind==='resume')||[];
 const begin=(e:React.FormEvent)=>{e.preventDefault();const profile=1;const teacherText=teacher==='broad'?'广泛面试，不指定具体导师。':'请模拟'+(teacherName.trim()||'指定老师')+'的面试视角，重点追问研究方法与本人贡献。';const prompt=[teacherText,target.trim()?'本次重点：'+target.trim():'本次不指定重点，由你根据资料安排问题。'].join(' ');const body={profile_revision:profile,track,max_questions:questions,target:prompt,material_id:material||null};if(medium==='video'){setParams({video:'start',track,target:prompt,max:String(questions)});return;}if(pending.current.key!==JSON.stringify(body))pending.current={key:JSON.stringify(body),id:crypto.randomUUID()};start.mutate({...body,request_id:pending.current.id});};
 return <div className="interview-page"><div className="page-narrow"><div className="page-head"><h1>开始面试</h1><p className="sub">先配置本次练习，开始后直接进入第一题。</p></div><form className="interview-setup" onSubmit={begin}>
 <label>面试内容<select value={track} onChange={e=>setTrack(e.target.value as api.Track)}>{Object.entries(api.tracks).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
 <label>面试老师<select value={teacher} onChange={e=>setTeacher(e.target.value)}>{teachers.map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>{teacher==='advisor'&&<label>老师姓名（可选）<input value={teacherName} onChange={e=>setTeacherName(e.target.value)} placeholder="例如：王老师"/></label>}
 <label>想重点练哪个问题（可选）<textarea rows={3} value={target} onChange={e=>setTarget(e.target.value)} placeholder="例如：我想重点练科研项目中的数据处理和本人贡献。"/></label>
 <label>使用简历（可选）<select value={material} onChange={e=>setMaterial(e.target.value)}><option value="">不使用简历</option>{resumes.map(d=><option key={d.id} value={d.id}>{d.title} · v{d.revision}</option>)}</select></label>
 <fieldset className="interview-choice"><legend>面试方式</legend><label><input type="radio" checked={medium==='text'} onChange={()=>setMedium('text')}/>文字面试</label><label><input type="radio" checked={medium==='video'} onChange={()=>setMedium('video')}/>视频面试</label></fieldset>
 <label>面试题数<select value={questions} onChange={e=>setQuestions(Number(e.target.value))}>{[2,3,5,6,8,10].map(n=><option key={n} value={n}>{n} 题</option>)}</select></label>
  {ready.data?.ready===false&&<p className="interview-error">面试模型尚未配置，请联系管理员。</p>}
 <button className="button button--primary" disabled={start.isPending||ready.data?.ready===false}>开始面试，进入第一题 <Play size={16}/></button>
 </form><div className="practice-links"><Link to="?view=preparation">题库与专项练习</Link></div></div></div>;
}
