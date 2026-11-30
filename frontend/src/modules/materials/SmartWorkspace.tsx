import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useBlocker, useNavigate } from 'react-router';
import Markdown from 'react-markdown';
import { useAuth } from '../accounts/AuthProvider';
import { getIntake } from '../profile-intake/api';
import type { Project } from '../applications/api';
import { request } from '../../shared/http';
import { Dialog } from '../../shared/Dialog';
import { formatDate } from '../../shared/format';
import * as api from './api';
import * as hub from './hubApi';
import { kindForItem, composeTextEdits } from './library';
import { ProjectPicker, projectName, useProjects, useRequestId } from './MaterialsHub';

type SmartKind = NonNullable<hub.SmartInput['kind']>;
const shortcuts: [SmartKind,string][] = [['statement','个人陈述'],['research_plan','研究计划'],['outreach','套磁邮件'],['introduction','自我介绍'],['recommender_brief','推荐人提纲']];
const asKind = (value: string): SmartKind => shortcuts.some(([k])=>k===value) ? value as SmartKind : 'custom';

export function SmartNew({initialKind,applicationId,itemId,project,onCreated}:{initialKind:string;applicationId:string|null;itemId:string|null;project?:Project;onCreated:(record:api.Material)=>void}) {
  const {user}=useAuth();const projects=useProjects();const take=useRequestId();
  const initialItem=project?.data.checklist?.find(i=>i.id===itemId);
  const [kind,setKind]=useState<SmartKind>(asKind(initialKind==='smart'?(kindForItem(initialItem?.title)??'custom'):initialKind));
  const [prompt,setPrompt]=useState(shortcuts.find(([k])=>k===initialKind)?.[1] ?? project?.data.checklist?.find(i=>i.id===itemId)?.title ?? '');
  const [application,setApplication]=useState(applicationId??'');const [language,setLanguage]=useState<'zh'|'en'>('zh');
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  const profile=useQuery({queryKey:['material-profile',user?.id],queryFn:()=>getIntake()});
  const caps=useQuery({queryKey:['materials',user?.id,'capabilities'],queryFn:api.capabilities});
  const submit=async(blank:boolean)=>{
    if(!user||busy)return;const owner=user.id;setBusy(true);setError('');
    const body={kind,prompt,application_id:application||null,item_id:application===applicationId?itemId:null,language,blank,profile_revision:profile.data?.latest?.profile_revision??null};
    try{onCreated(await hub.smart({ use_profile: true,...body,request_id:take(body)},owner));}catch(value){setError(api.materialError(value));}finally{setBusy(false);}
  };
  const selected=projects.data?.find(p=>p.id===application)??project;
  return <div className="materials-page page-narrow smart-new"><Link className="back-link" to="/materials">← 全部材料</Link>
    <div className="page-head"><h1>智能材料<span className="sub">{project?`用于 ${projectName(project)}${itemId?` · ${project.data.checklist?.find(i=>i.id===itemId)?.title??''}`:''}`:'把履历写成适合这次申请的材料。'}</span></h1></div>
    {error&&<p className="material-error" role="alert">{error}</p>}
    <form className="smart-compose" onSubmit={e=>{e.preventDefault();void submit(false);}}><fieldset disabled={busy}>
      <label>想写什么？<textarea required aria-label="想写什么？" placeholder="想写什么？" rows={5} maxLength={2000} value={prompt} onChange={e=>{setPrompt(e.target.value);setKind('custom');}} /></label>
      <div className="material-actions smart-shortcuts">{shortcuts.map(([id,label])=><button key={id} className="button button--secondary" type="button" aria-pressed={kind===id} onClick={()=>{setKind(id);setPrompt(label);}}>{label}</button>)}</div>
      <ProjectPicker value={application} onChange={setApplication} projects={projects.data??(project?[project]:[])} />
      <div className="segmented" role="group" aria-label="写作语言">{(['zh','en'] as const).map(id=><button type="button" key={id} aria-pressed={language===id} onClick={()=>setLanguage(id)}>{id==='zh'?'中文':'英文'}</button>)}</div>
      {selected?.data.material_requirements&&<details><summary>学校要求</summary><p className="smart-requirements">{selected.data.material_requirements}</p></details>}
      {profile.data?.latest&&<Link className="text-link" to="/profile">查看个人画像</Link>}
      {profile.isError&&<p role="alert">个人画像读取失败。</p>}
      {!profile.isPending&&!profile.data?.latest&&<p>先完善<Link className="text-link" to="/profile">个人画像</Link>。</p>}
      {caps.data?.generation_ready===false&&<p role="status">智能生成暂未配置。</p>}
      <div className="material-actions"><button className="button button--primary" type="submit" disabled={!prompt.trim()||!profile.data?.latest||!caps.data?.generation_ready}>{busy?'正在生成…':'生成草稿'}</button><button className="button button--secondary" type="button" disabled={!prompt.trim()} onClick={()=>void submit(true)}>手动新建</button></div>
    </fieldset></form>
  </div>;
}

type Suggestion={base:string;result:hub.Assist;decisions:Record<string,boolean>};
function compose(assist:Suggestion) {
  return composeTextEdits(assist.base,assist.result.changes,assist.decisions);
}

export function SmartEditor({record,listHref,onConverted}:{record:api.Material;listHref:string;onConverted:(record:api.Material)=>void}) {
  const {user}=useAuth();const cache=useQueryClient();const take=useRequestId();const navigate=useNavigate();
  const [saved,setSaved]=useState(record);const [title,setTitle]=useState(record.title);const [body,setBody]=useState(record.body);
  const [ask,setAsk]=useState('');const [suggestion,setSuggestion]=useState<Suggestion|null>(null);
  const [busy,setBusy]=useState('');const [error,setError]=useState('');const [notice,setNotice]=useState('');
  const [evidence,setEvidence]=useState(false);const [mobile,setMobile]=useState('content');const [conflict,setConflict]=useState(false);
  const leaving=useRef(false);const hydrating=useRef(true);const initialRevision=useRef(record.revision);
  const contentRef=useRef(body);contentRef.current=body;
  const history=useQuery({queryKey:['materials',user?.id,'versions',record.id],queryFn:()=>api.versions(record.id)});
  const draftKey=`baoyan.material-draft.${user?.id}.${record.id}`;
  const dirty=body!==saved.body||title!==saved.title;
  const blocker=useBlocker(({currentLocation,nextLocation})=>dirty&&!leaving.current&&(currentLocation.pathname!==nextLocation.pathname||currentLocation.search!==nextLocation.search));
  useEffect(()=>{
    try{const raw=sessionStorage.getItem(draftKey);const draft=raw?JSON.parse(raw):null;if(draft&&typeof draft.title==='string'&&draft.title.length<=200&&typeof draft.body==='string'&&draft.body.length<=40000&&Number.isInteger(draft.base_revision)&&draft.base_revision>=1){setTitle(draft.title);setBody(draft.body);initialRevision.current=draft.base_revision;setNotice('已恢复未保存的编辑。');if(draft.base_revision!==record.revision)setConflict(true);}}
    catch{/* Draft storage is optional. */}
  },[]);
  useEffect(()=>{
    if(hydrating.current){hydrating.current=false;return;}
    try{if(dirty)sessionStorage.setItem(draftKey,JSON.stringify({title,body,base_revision:initialRevision.current}));else sessionStorage.removeItem(draftKey);}catch{/* Server save remains available. */}
  },[title,body,dirty]);
  useEffect(()=>{if(!dirty)return;const guard=(e:BeforeUnloadEvent)=>e.preventDefault();window.addEventListener('beforeunload',guard);return()=>window.removeEventListener('beforeunload',guard);},[dirty]);
  useEffect(()=>{if(record.revision<=saved.revision)return;if(dirty){setConflict(true);setError('材料已在其他页面更新。当前编辑仍保留，请先备份再读取最新。');}else adopt(record);},[record]);
  const adopt=(next:api.Material)=>{setSaved(next);setTitle(next.title);setBody(next.body);initialRevision.current=next.revision;setConflict(false);setSuggestion(null);};
  const save=async(owner:string)=>{
    if(!dirty)return saved;
    const next=await request<api.Material>(`/materials/documents/${record.id}`,{method:'PATCH',expectedUser:owner,body:JSON.stringify({expected_revision:initialRevision.current,title,body,reviewed:false})});
    adopt(next);cache.setQueryData(['materials',owner,'document',record.id],next);void cache.invalidateQueries({queryKey:['materials',owner,'documents']});void history.refetch();setNotice('已保存。');return next;
  };
  const execute=async(name:string,action:(owner:string)=>Promise<void>)=>{if(!user||busy)return;const owner=user.id;setBusy(name);setError('');setNotice('');try{await action(owner);}catch(value){setError(api.materialError(value));}finally{setBusy('');}};
  const ai=async(operation:'revise'|'review')=>execute(operation,async owner=>{
    const base=body;const payload={document_id:record.id,body:base,instruction:operation==='revise'?ask:'',application_id:saved.application_id??null};
    const result=await hub.assist(operation,{...payload,request_id:take([operation,payload])},owner);
    if(contentRef.current===base){setSuggestion({base,result,decisions:{}});if(operation==='revise')setAsk('');}
  });
  const decide=(id:string,accepted:boolean)=>{if(!suggestion)return;const next={...suggestion,decisions:{...suggestion.decisions,[id]:accepted}};setSuggestion(next);setBody(compose(next));};
  const pending=!!suggestion?.result.changes.some(c=>!(c.id in suggestion.decisions));
  const currentSave=useRef(()=>{});currentSave.current=()=>{if(!pending&&dirty&&!busy&&title.trim())void execute('save',async owner=>{await save(owner);});};
  useEffect(()=>{const handler=(event:KeyboardEvent)=>{if((event.metaKey||event.ctrlKey)&&event.key.toLowerCase()==='s'){event.preventDefault();currentSave.current();}};window.addEventListener('keydown',handler);return()=>window.removeEventListener('keydown',handler);},[]);
  return <div className="materials-page smart-editor" data-tab={mobile}>
    <Link className="back-link" to={listHref}>← 全部材料</Link>
    <div className="page-head"><h1>{title||'智能材料'}{saved.kind!=='custom'&&<span className="hub-kind">{api.kinds[saved.kind]}</span>}<span className="sub">编辑正文，预览这份材料。</span></h1><div className="page-actions"><button className="button button--primary" type="button" disabled={!!busy||!dirty||!title.trim()||pending} onClick={()=>void execute('save',async owner=>{await save(owner);})}>{busy==='save'?'正在保存…':dirty?'保存':'已保存'}</button></div></div>
    {error&&<p role="alert" className="material-error">{error}</p>}{notice&&<p role="status" className="material-notice">{notice}</p>}
    <div className="material-actions smart-toolbar">
      {(['pdf','docx'] as const).map(format=><button className="button button--secondary" key={format} type="button" disabled={!!busy||pending} onClick={()=>void execute('export',async owner=>{const target=await save(owner);await api.download(`documents/${target.id}/export/${format}?revision=${target.revision}`,target.title+'.'+format);})}>导出 {format==='pdf'?'PDF':'Word'}</button>)}
      <details className="smart-history"><summary>历史版本</summary><ul>{history.data?.map(v=><li key={v.revision}><button className="text-button" type="button" disabled={!!busy} onClick={()=>{if(!dirty||window.confirm('当前修改还未保存，载入历史版本？'))void execute('history',async()=>{const old=await api.version(record.id,v.revision);setTitle(old.title);setBody(old.body);setSuggestion(null);setNotice('已载入历史内容，保存后生效。');});}}>{formatDate(v.updated_at)}</button></li>)}</ul></details>
      <button className="text-button" type="button" onClick={()=>setEvidence(!evidence)}>查看依据</button>
      {conflict&&<button className="button button--secondary" type="button" disabled={!!busy} onClick={()=>{if(window.confirm('放弃未保存修改并读取最新内容？'))void execute('reload',async()=>{adopt(await api.material(record.id));});}}>读取最新</button>}
      {saved.kind==='resume'&&!saved.content&&<button className="button button--secondary" type="button" disabled={!!busy} onClick={()=>void execute('structure',async owner=>{const current=await save(owner);const payload={expected_revision:current.revision};const next=await hub.structure(record.id,{...payload,request_id:take(['structure',payload])},owner);adopt(next);leaving.current=true;onConverted(next);})}>转成结构化简历</button>}
      <button className="text-button material-delete" type="button" disabled={!!busy} onClick={()=>{if(window.confirm('删除这份材料及全部历史？'))void execute('delete',async owner=>{await request(`/materials/documents/${record.id}`,{method:'DELETE',expectedUser:owner});try{sessionStorage.removeItem(draftKey);}catch{/* Optional draft storage. */}leaving.current=true;void cache.invalidateQueries({queryKey:['materials',owner]});navigate(listHref);});}}>删除材料</button>
    </div>
    {evidence&&<section className="smart-evidence" aria-label="生成依据"><ul>{saved.evidence?.filter(e=>saved.evidence_ids?.includes(e.id)).map(e=><li key={e.id}><strong>{e.source}</strong><p>{e.text}</p></li>)}</ul>{!!saved.missing_information?.length&&<><h2>待补充</h2><ul>{saved.missing_information.map((s,i)=><li key={i}>{s}</li>)}</ul></>}{saved.mentor_context&&<Link className="text-link" to={`/mentor-outreach?job=${saved.mentor_context.preparation_id}`}>查看论文依据</Link>}</section>}
    <div className="segmented smart-mobile-tabs" role="group" aria-label="编辑视图">{[['content','内容'],['preview','预览']].map(([id,label])=><button type="button" key={id} aria-pressed={mobile===id} onClick={()=>setMobile(id)}>{label}</button>)}</div>
    <div className="smart-columns"><section className="smart-content" aria-label="材料编辑">
      <label>材料标题<input value={title} maxLength={200} disabled={!!busy} onChange={e=>setTitle(e.target.value)} /></label>
      <label>正文<textarea aria-label="正文" value={body} maxLength={40000} rows={22} disabled={!!busy} onChange={e=>{setBody(e.target.value);setSuggestion(null);}} /></label>
      <section className="page-section smart-assist" aria-labelledby="smart-ai-title"><div className="page-section-head"><h2 id="smart-ai-title">AI 修改</h2><button className="button button--secondary" type="button" disabled={!!busy||pending} onClick={()=>void ai('review')}>AI 审阅</button></div>
        {busy==='revise'||busy==='review'?<p role="status">{busy==='review'?'正在审阅…':'正在修改…'}</p>:suggestion&&<div className="smart-suggestions" aria-label="修改建议">
          {!!suggestion.result.issues.length&&<ul>{suggestion.result.issues.map((s,i)=><li key={i}>{s}</li>)}</ul>}
          {!suggestion.result.changes.length&&<p>没有可采用的修改。</p>}
          {suggestion.result.changes.map((change,i)=><div className="smart-change" key={change.id}><h3>第 {i+1} 处</h3>{change.before&&<del>{change.before}</del>}{change.after&&<ins>{change.after}</ins>}<div className="material-actions"><button className="text-button" type="button" aria-label={`采用第 ${i+1} 处`} disabled={suggestion.decisions[change.id]===true} onClick={()=>decide(change.id,true)}>{suggestion.decisions[change.id]===true?'已采用':'采用'}</button><button className="text-button" type="button" aria-label={`撤销第 ${i+1} 处`} disabled={suggestion.decisions[change.id]===false} onClick={()=>decide(change.id,false)}>{suggestion.decisions[change.id]===false?'已撤销':'撤销'}</button></div></div>)}
          {!!suggestion.result.dropped.length&&<ul>{suggestion.result.dropped.map((s,i)=><li key={i}>{s}</li>)}</ul>}
        </div>}
        <form onSubmit={e=>{e.preventDefault();void ai('revise');}}><label>告诉 AI 怎么改<textarea rows={3} value={ask} maxLength={1000} disabled={!!busy} onChange={e=>setAsk(e.target.value)} placeholder="例如：缩短开头，突出我负责的工作" /></label><button className="button button--primary" type="submit" disabled={!!busy||pending||!ask.trim()}>发送</button></form>
      </section>
    </section><section className="smart-preview" aria-label="A4 预览"><div className="smart-paper"><h2>{title}</h2><Markdown components={{img:()=>null,a:({children,href})=><a href={href} target="_blank" rel="noreferrer">{children}</a>}}>{body}</Markdown></div></section></div>
    <Dialog open={blocker.state==='blocked'} title="修改尚未保存" onClose={()=>{if(blocker.state==='blocked')blocker.reset();}}><div className="material-actions"><button className="button button--secondary" onClick={()=>{if(blocker.state==='blocked')blocker.reset();}}>继续编辑</button><button className="button button--primary" onClick={()=>{if(blocker.state==='blocked'){try{sessionStorage.removeItem(draftKey);}catch{/* Optional draft storage. */}blocker.proceed();}}}>放弃修改并离开</button></div></Dialog>
  </div>;
}
