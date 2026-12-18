import { Loading } from '../../shared/Loading';
import { PageHead } from '../../shared/PageHead';
import { Card } from '../../shared/Card';
import { Skeleton } from '../../shared/Skeleton';
import {generationReason} from './generationReason';
import { ResearchEvidence, SavedLinks, identityChanged, type Selection } from './ResearchEvidence';
import { projectSignature, remapProjectSelection } from './projectSelection';
import {PaperReading} from './PaperReading';
import {networks} from '../mentor-intents/api';
import {useEffect,useRef,useState,type ReactNode} from 'react';
import {Link,useSearchParams} from 'react-router';
import {useMutation,useQueries,useQuery,useQueryClient} from '@tanstack/react-query';
import {Search,FilePenLine} from 'lucide-react';
import Markdown from 'react-markdown';
import {useAuth} from '../accounts/AuthProvider';
import {getIntake} from '../profile-intake/api';
import * as intents from '../mentor-intents/api';
import {IntentPicker} from './IntentPicker';
import * as material from '../materials/api';
import * as applications from '../applications/api';
import {ApiError} from '../../shared/http';
import {formatDate} from '../../shared/format';
import {Dialog} from '../../shared/Dialog';
import * as api from './api';
import './outreach.css';

function OutreachSteps({record=false}:{record?:boolean}){
 return <ol className="outreach-steps" aria-label="联系准备步骤"><li aria-current={!record?'step':undefined}>1选导师</li><li aria-current={record?'step':undefined}>2核对论文</li><li>3生成草稿</li><li>4记入申请</li></ol>;
}

function SourceView({jobId,source}:{jobId:string;source:api.Source}){
 const [open,setOpen]=useState(false);const text=useQuery({queryKey:['outreach-source',jobId,source.id],queryFn:()=>api.source(jobId,source.id),enabled:open,retry:false});
 return <li><a href={source.url} target="_blank" rel="noopener noreferrer">{source.title||source.url}</a><span className="outreach-meta">读取于{formatDate(source.fetched_at)}{source.text_truncated?' · 仅保留前段':''}</span><button className="text-link" type="button" aria-expanded={open} onClick={()=>setOpen(!open)}>{open?'收起读取快照':'查看读取快照'}</button>{open&&(text.isPending?<p role="status">正在读取…</p>:text.isError?<p role="alert">{api.message(text.error)}</p>:<pre>{text.data.text}</pre>)}</li>;
}

function Preparation({job,onChange,actions}:{job:api.Job;onChange:()=>void;actions:ReactNode}){
 const auth=useAuth(),cache=useQueryClient();const storageKey=`baoyan.outreach-form.${auth.user?.id}.${job.id}`;
 const [initial]=useState(()=>{try{const value=JSON.parse(sessionStorage.getItem(storageKey)||'null');return value&&typeof value.requirements==='string'?value:null;}catch{return null;}});
 const [paperIds,setPaperIds]=useState<string[]>(Array.isArray(initial?.paperIds)?initial.paperIds.slice(0,1):[]),[requirements,setRequirements]=useState<string>(initial?.requirements?.slice(0,3000)||''),[language,setLanguage]=useState<'zh'|'en'>(initial?.language==='en'?'en':'zh'),[attachmentIds,setAttachmentIds]=useState<string[]>(Array.isArray(initial?.attachmentIds)?initial.attachmentIds.slice(0,3):[]);
 const [targetConfirmed,setTargetConfirmed]=useState(false),[authorsConfirmed,setAuthorsConfirmed]=useState(false),[draftId,setDraftId]=useState(''),[projectId,setProjectId]=useState(''),[projectOffset,setProjectOffset]=useState(0),[adoptConfirmed,setAdoptConfirmed]=useState(false),[deleting,setDeleting]=useState(false);
 const pending=useRef<{signature:string;id:string}|null>(null),adoptPending=useRef<{signature:string;id:string}|null>(null);
 const profiles=useQuery({queryKey:['profile-intake'],queryFn:()=>getIntake()});
 const [useProfile,setUseProfile]=useState(false);
 const [selection,setSelection]=useState<Selection>({match_index:job.intent_snapshot?.matches?.length ? job.intent_snapshot.matches.length-1 : null,use_my_reason:false,use_research:false,note_ids:[],project_ids:[]});
 const [readingIds,setReadingIds]=useState<string[]>([]);
 const [omitPapers,setOmitPapers]=useState(false);
 const inheritedCount=job.papers.filter(p=>p.title_evidence.source_id.startsWith('NET')).length;
 const intentId=job.request.intent_id;
 const legacy=useQuery({
   queryKey:['outreach-network-links',job.id,intentId],
   enabled:!!intentId && job.papers.some(p=>p.title_evidence.source_id.startsWith('NET')&&!p.article_url),
   queryFn:()=>networks(intentId!),retry:false,staleTime:Infinity,
 });
 function paperLink(paper:api.Paper){
   const sid=paper.title_evidence.source_id;
   const source=job.sources.find(s=>s.id===sid)?.url;
   const index=sid.startsWith('NET')&&source&&/^https:\/\/openalex\.org\/W\d+$/.test(source)?source:'';
   const url=paper.article_url||(index&&legacy.data?.flatMap(n=>n.result.papers||[]).find(w=>w.id===index)?.url);
   return url&&/^https:\/\/(?:doi\.org\/10\.\d{4,9}\/\S+|arxiv\.org\/abs\/\S+|openalex\.org\/W\d+)$/.test(url)?url:index;
 }
 const draftPaperIds=omitPapers||!job.papers.length?[]:paperIds;
 const [activePaperId,setActivePaperId]=useState(job.papers[0]?.id || '');
 const activePaper=job.papers.find(p=>p.id===activePaperId) || job.papers[0];
 const readingNotes=useQueries({queries:job.papers.map(p=>({queryKey:['paper-reading',job.id,p.id],queryFn:()=>api.reading(job.id,p.id)}))});
 useEffect(()=>{if(!readingIds.length&&activePaper)setPaperIds([activePaper.id]);},[activePaper?.id,readingIds.length]);
 const paperSearch=useMutation({mutationFn:()=>api.searchPapers(job.id),onSuccess:result=>{cache.setQueryData(['outreach-job',job.id],result);}});
 const writingRevision=useProfile?(job.request.profile_revision||profiles.data?.latest?.profile_revision):undefined;
 const files=useQuery({queryKey:['outreach-files'],queryFn:material.files});
 const drafts=useQuery({queryKey:['outreach-drafts',job.id],queryFn:()=>api.drafts(job.id)});
 const selectedDraft=useQuery({queryKey:['outreach-draft',draftId],queryFn:()=>material.material(draftId),enabled:!!draftId,retry:false});
 const projects=useQuery({queryKey:['outreach-projects',job.target.school,projectOffset],queryFn:()=>applications.projects('active',job.target.school,projectOffset)});
 const project=useQuery({queryKey:['outreach-project',projectId],queryFn:()=>applications.project(projectId),enabled:!!projectId,retry:false});
 useEffect(()=>{try{sessionStorage.setItem(storageKey,JSON.stringify({paperIds,requirements,language,attachmentIds}));}catch{/* Current form remains editable. */}},[paperIds,requirements,language,attachmentIds,storageKey]);
 const generation=useMutation({mutationFn:()=>{const body={...selection,project_signatures:selection.project_ids.map(index=>{const project=job.projects?.[index];return project?projectSignature(project):'';}),use_profile:useProfile,profile_revision:writingRevision,paper_ids:draftPaperIds,reading_paper_ids:readingIds.filter(id=>draftPaperIds.includes(id)),requirements,language,attachment_ids:attachmentIds,target_confirmed:true as const,paper_author_confirmed:!!draftPaperIds.length&&authorsConfirmed};const signature=JSON.stringify(body);if(pending.current?.signature!==signature)pending.current={signature,id:crypto.randomUUID()};return api.generate(job.id,{...body,request_id:pending.current.id});},retry:false,onSuccess:doc=>{pending.current=null;setDraftId(doc.id);cache.setQueryData(['outreach-draft',doc.id],doc);void drafts.refetch();void cache.invalidateQueries({queryKey:['materials']});},onError:error=>{if(error instanceof ApiError&&!['GENERATION_IN_PROGRESS','INTERNAL_ERROR'].includes(error.code))pending.current=null;if(error instanceof ApiError&&error.code==='OUTREACH_PROJECTS_CHANGED'){setTargetConfirmed(false);void cache.invalidateQueries({queryKey:['outreach-job',job.id]});}}});
 const projectList=job.projects ?? [];
 const projectKey=projectList.map(projectSignature).join('\n');
 const previousProjects=useRef(projectList);
 useEffect(()=>{
   const previous=previousProjects.current;previousProjects.current=projectList;
   if(previous.length===projectList.length&&previous.every((project,i)=>projectSignature(project)===projectSignature(projectList[i])))return;
   const result=remapProjectSelection(previous,projectList,selection.project_ids);
   if(!result.dropped&&!result.project_ids.some((value,i)=>value!==selection.project_ids[i]))return;
   setSelection(current=>({...current,project_ids:remapProjectSelection(previous,projectList,current.project_ids).project_ids}));
   if(result.dropped){setTargetConfirmed(false);generation.reset();}
 },[projectKey]);
 useEffect(()=>{if(!requirements.trim()||generation.isSuccess)return;const warn=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue='';};window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn);},[requirements,generation.isSuccess]);
 const adoption=useMutation({mutationFn:()=>{const doc=selectedDraft.data!;const body={material_id:doc.id,material_revision:doc.revision,project_id:projectId||null,expected_revision:projectId?project.data!.revision:null,confirmed:true as const};const signature=JSON.stringify(body);if(adoptPending.current?.signature!==signature)adoptPending.current={signature,id:crypto.randomUUID()};return api.adopt(job.id,{...body,request_id:adoptPending.current.id});},retry:false,onSuccess:()=>{adoptPending.current=null;setAdoptConfirmed(false);void cache.invalidateQueries({queryKey:['outreach-project',projectId]});void cache.invalidateQueries({queryKey:['applications']});}});
 const remove=useMutation({mutationFn:()=>api.remove(job.id),onSuccess:()=>{setDeleting(false);onChange();}});
 const toggleFile=(id:string)=>setAttachmentIds(ids=>ids.includes(id)?ids.filter(i=>i!==id):[...ids,id].slice(0,3));
 const selectedPapers=job.papers.filter(p=>draftPaperIds.includes(p.id));
 const disabledReason=generationReason({generating:generation.isPending,preparing:api.active(job),targetConfirmed,authorsRequired:!!draftPaperIds.length,authorsConfirmed,papersComplete:selectedPapers.length===draftPaperIds.length,readingRequired:selectedPapers.some(p=>!p.author_evidence&&!readingIds.includes(p.id)),profileRequired:useProfile&&!writingRevision});
 return <><Card className="outreach-record-heading"><header className="outreach-target"><h2>{job.target.name}</h2><p>{job.target.school} · {job.target.department}</p><p>{job.intent_snapshot?.contact_email ? '自存邮箱 · '+job.intent_snapshot.contact_email : '邮箱 · '+(job.target.email||'未取得')}</p><Link to={job.request.intent_id ? '/mentor-intents?id='+job.request.intent_id : '/mentor-intents'}>意向导师{job.intent_snapshot && ' · v'+job.intent_snapshot.revision}</Link></header>
 {job.error&&<p role="alert" className="outreach-error">{api.message(job.error)}</p>}
 {(api.active(job)||job.can_resume)&&actions}
 <details className="outreach-clues" key={job.id}>
   <summary><span className="outreach-status" role="status"><strong>{api.states[job.status]}</strong>{api.active(job) && ' · '+api.stages[job.stage]}</span></summary>
 {!api.active(job)&&<p>{api.stages[job.stage]}</p>}
 {inheritedCount>0&&<p>已从意向导师的合作网络带入 {inheritedCount} 篇论文的题名和署名信息。</p>}
 {!api.active(job)&&!job.can_resume&&actions}
 {!!job.gaps.length&&<ul className="outreach-gaps">{job.gaps.map((item,i)=><li key={i}>{item}</li>)}</ul>}
 </details>
 </Card><OutreachSteps record /><div className="outreach-record-layout"><div className="outreach-evidence"><section className="card outreach-papers page-section"><h2>论文依据</h2>{!job.papers.length?<p className="muted">{api.active(job)?'正在检索论文线索…':'没有找到论文依据。'}</p> :<><label>选择阅读的论文<select aria-label="选择阅读的论文" name="reading-paper" value={activePaper?.id || ''} onChange={event=>{setActivePaperId(event.target.value);setAuthorsConfirmed(false);generation.reset();}}>{job.papers.map(paper=><option key={paper.id} value={paper.id}>{paper.title}</option>)}</select></label>{job.papers.map(paper=><article key={paper.id} hidden={paper.id!==activePaper?.id} className="outreach-paper"><h3 className="outreach-paper-title">{paper.title}</h3><p className="outreach-meta">{paper.published_year?`${paper.published_year}年`:'发表时间未知'} · {api.levels[paper.content_level]}</p><blockquote>{paper.title_evidence.quote}</blockquote>{paper.author_evidence?<p>{paper.author_evidence.source_id.startsWith('NET')?'索引元数据署名：':'作者原文：'}{paper.author_evidence.quote}</p>:<p className="outreach-error">作者原文不足，请核对作者归属；可保存阅读笔记后选择用于邮件。</p>}{paper.content_evidence.map((quote,i)=><blockquote key={i}>{quote.quote}</blockquote>)}<p>{paper.fit_note}</p><details><summary>参考的本人资料与待核对项</summary><ul>{paper.profile_fact_ids.map(id=>{const fact=job.profile_facts.find(f=>f.id===id);return fact?<li key={id}><strong>{fact.source}</strong>：{fact.text}</li>:null;})}{paper.unknowns.map((v,i)=><li key={`gap-${i}`}>{v}</li>)}</ul></details><PaperReading articleUrl={paperLink(paper)} jobId={job.id} paper={paper} /></article>)}</>}</section>
 {!job.papers.length&&!api.active(job)&&<div><button className="button button--secondary" type="button" disabled={paperSearch.isPending} onClick={()=>paperSearch.mutate()}>按代表论文题名继续检索</button>{paperSearch.isError&&<p role="alert">{api.message(paperSearch.error)}</p>}</div>}
 </div><div className="outreach-writing"><section className="card outreach-draft-form page-section"><h2>写联系草稿</h2>
  <ResearchEvidence job={job} revision={writingRevision} selection={selection} onChange={value=>{setSelection(value);setTargetConfirmed(false);generation.reset();}} disabled={generation.isPending||api.active(job)} />
  {!!job.papers.length&&<label className="outreach-check"><input type="checkbox" checked={omitPapers} disabled={generation.isPending} onChange={e=>{setOmitPapers(e.target.checked);generation.reset();}}/>不使用论文依据</label>}{!omitPapers&&!!job.papers.length&&<><label>使用哪篇论文的阅读体会<select aria-label="使用哪篇论文的阅读体会" name="draft-reading-paper" value={readingIds[0] || ''} disabled={generation.isPending} onChange={event=>{const id=event.target.value;setReadingIds(id?[id]:[]);setPaperIds(id?[id]:activePaper?[activePaper.id]:[]);setAuthorsConfirmed(false);generation.reset();}}><option value="">不使用阅读体会，仅参考当前论文线索</option>{job.papers.map((paper,index)=>{const note=readingNotes[index].data;const available=!!(note?.reflection?.trim()||note?.model_summary?.trim());return <option key={paper.id} value={paper.id} disabled={!available}>{paper.title}{available?'':'（尚未保存阅读体会或总结）'}</option>;})}</select></label><p className="muted">{readingIds.length?'邮件将使用所选论文已保存的阅读体会／总结。':'邮件仅参考当前阅读区选中的论文线索，不使用阅读体会。'}</p></>}{(omitPapers||!job.papers.length)&&<p className="muted">可直接起草联系邮件，正文将依据已知的导师信息和你提供的材料。</p>}<label className="outreach-check"><input type="checkbox" checked={useProfile} onChange={e=>{setUseProfile(e.target.checked);generation.reset();}}/>使用个人画像生成草稿</label>{useProfile?(writingRevision?<p className="muted">结合个人画像生成草稿。</p>:<p>还没有个人画像。可以先完善<Link to="/profile">个人画像</Link>，或取消勾选直接生成。</p>):<p className="muted">根据导师信息、所选依据、写作要求和附件起草；缺失的个人信息留待填写。</p>}<label className="outreach-check"><input type="checkbox" checked={targetConfirmed} onChange={e=>setTargetConfirmed(e.target.checked)}/>已核对导师姓名、院校和公开身份</label>{!!draftPaperIds.length&&<label className="outreach-check"><input type="checkbox" checked={authorsConfirmed} onChange={e=>setAuthorsConfirmed(e.target.checked)}/>已核对所选论文的作者归属与内容层级</label>}
  <div className="outreach-grid"><label>邮件语言<select aria-label="邮件语言" name="outreach-language" value={language} onChange={e=>setLanguage(e.target.value as 'zh'|'en')}><option value="zh">中文</option><option value="en">英文</option></select></label></div>
  <label>写作补充<textarea aria-label="写作补充" name="outreach-requirements" autoComplete="off" rows={4} maxLength={3000} value={requirements} disabled={generation.isPending} onChange={e=>{setRequirements(e.target.value);generation.reset();}} placeholder="例如：重点介绍本人负责的项目部分，询问是否接受推免生联系…"/></label>
  <details><summary>附件（可选，最多3份）</summary><div className="outreach-files">{files.isPending?<p>正在读取…</p>:files.isError?<p role="alert">{api.message(files.error)}</p>:files.data.length?files.data.map(file=><label className="outreach-check" key={file.id}><input type="checkbox" checked={attachmentIds.includes(file.id)} disabled={!file.text.trim()||(!attachmentIds.includes(file.id)&&attachmentIds.length>=3)} onChange={()=>toggleFile(file.id)}/>{file.filename}{!file.text.trim()?'（尚无可用文字）':''}</label>):<p className="muted">还没有附件。</p>}<Link to="/materials">打开材料库</Link></div></details>
  <div className="outreach-row"><button className="button button--primary" type="button" aria-describedby={disabledReason?`generation-reason-${job.id}`:undefined} disabled={(useProfile&&!writingRevision)||api.active(job)||generation.isPending||!targetConfirmed||(!!draftPaperIds.length&&!authorsConfirmed)||selectedPapers.length!==draftPaperIds.length||selectedPapers.some(p=>!p.author_evidence&&!readingIds.includes(p.id))} onClick={()=>generation.mutate()}><FilePenLine size={16} aria-hidden="true"/>{generation.isPending?'正在生成并保存…':'生成联系草稿'}</button>{disabledReason&&<p id={`generation-reason-${job.id}`} className="outreach-disabled-reason" role="status">{disabledReason}</p>}</div>
  <Loading active={generation.isPending} label="正在生成并保存…" />
  {generation.isError&&<p role="alert" className="outreach-error">{api.message(generation.error)} 若网络中断，先刷新已有草稿，确认是否已经保存。</p>}</section>
 <section className="card outreach-saved page-section"><div className="page-section-head"><h2>已有草稿</h2><button type="button" className="text-link" onClick={()=>{void drafts.refetch();if(draftId)void selectedDraft.refetch();}}>刷新草稿</button></div>{drafts.isPending?<p>正在读取…</p>:drafts.isError?<p role="alert">{api.message(drafts.error)}</p>:drafts.data.length?<label>选择草稿<select aria-label="选择草稿" name="saved-outreach" value={draftId} onChange={e=>{setDraftId(e.target.value);setAdoptConfirmed(false);adoption.reset();}}><option value="">请选择一份</option>{drafts.data.map(doc=><option key={doc.id} value={doc.id}>{doc.title} · v{doc.revision}</option>)}</select></label>:<p className="muted">还没有草稿。</p>}{selectedDraft.isError&&<p role="alert">{api.message(selectedDraft.error)}</p>}
  {selectedDraft.data&&<><div className="outreach-draft-head"><h3>{selectedDraft.data.title}</h3><Link to={`/materials?document=${selectedDraft.data.id}`}>在材料库编辑</Link></div><div className="outreach-preview"><Markdown skipHtml components={{img:()=>null,a:({children,href})=><a href={href} target="_blank" rel="noopener noreferrer">{children}</a>}}>{selectedDraft.data.body}</Markdown></div>{!!selectedDraft.data.missing_information?.length&&<ul className="outreach-gaps">{selectedDraft.data.missing_information.map((item,i)=><li key={i}>{item}</li>)}</ul>}
  <h3>记入申请项目</h3><label>关联项目<select aria-label="关联项目" name="outreach-project" value={projectId} onChange={e=>{setProjectId(e.target.value);setAdoptConfirmed(false);adoption.reset();}}><option value="">新建本校的导师联系准备项目</option>{projects.data?.items.filter(p=>p.data.school===job.target.school).map(p=><option key={p.id} value={p.id}>{p.data.program||p.data.department||p.data.school} · v{p.revision}</option>)}</select></label>{projects.data&&projects.data.total>30&&<div className="outreach-row"><button className="text-link" type="button" disabled={projectOffset===0} onClick={()=>setProjectOffset(n=>Math.max(0,n-30))}>上一页项目</button><button className="text-link" type="button" disabled={projectOffset+30>=projects.data.total} onClick={()=>setProjectOffset(n=>n+30)}>下一页项目</button></div>}{projects.isError&&<p role="alert">{api.message(projects.error)}</p>}{project.isError&&projectId&&<p role="alert">{api.message(project.error)}</p>}
  <label className="outreach-check"><input type="checkbox" checked={adoptConfirmed} onChange={e=>setAdoptConfirmed(e.target.checked)}/>将当前草稿记为“准备联系”，尚未发送</label><div className="outreach-row"><button className="button button--secondary" type="button" disabled={!adoptConfirmed||adoption.isPending||!!projectId&&!project.data} onClick={()=>adoption.mutate()}>{adoption.isPending?'正在记录…':'保存联系记录'}</button></div>{adoption.isError&&<p role="alert" className="outreach-error">{api.message(adoption.error)} <button type="button" className="text-link" onClick={()=>project.refetch()}>刷新项目</button></p>}{adoption.data&&<p role="status" className="outreach-success">已记录草稿版本与材料清单。<Link to={`/applications?project=${adoption.data.id}`}>查看申请项目</Link></p>}</>}</section>
 </div></div><section className="card outreach-sources page-section"><h2>已读来源</h2><ul>{job.sources.map(source=><SourceView key={source.id} jobId={job.id} source={source}/>)}</ul></section>
 <div className="outreach-delete"><button type="button" className="text-link" disabled={api.active(job)} onClick={()=>setDeleting(true)}>删除这份导师准备记录</button></div><Dialog open={deleting} onClose={()=>setDeleting(false)} title="删除这份导师准备记录？"><p>此处的论文整理和网页快照会删除。材料库中的草稿和已记入的申请项目独立保留。</p><div className="outreach-row"><button className="button button--secondary" type="button" onClick={()=>setDeleting(false)}>保留记录</button><button className="button button--secondary outreach-destructive" type="button" disabled={remove.isPending} onClick={()=>remove.mutate()}>确认删除记录</button></div>{remove.isError&&<p role="alert">{api.message(remove.error)}</p>}</Dialog></>;
}

export default function OutreachPage(){
 const cache=useQueryClient();const [params,setParams]=useSearchParams();const selected=params.get('job')||'';
 const [intentId,setIntentId]=useState(params.get('intent')||''),[urls,setUrls]=useState(''),[maxSearches,setMaxSearches]=useState(2),[maxPages,setMaxPages]=useState(4);
 const pending=useRef<{signature:string;id:string}|null>(null);const resultRef=useRef<HTMLElement>(null);
 const caps=useQuery({queryKey:['outreach-capabilities'],queryFn:api.capabilities});
 const favorites=useQuery({queryKey:['outreach-intents'],queryFn:()=>intents.list(new URLSearchParams({state:'all',limit:'1000'}))});
 const discoveryId=params.get('discovery')||'';
 const candidateParam=params.get('candidate');
 const candidateIndex=candidateParam!==null&&/^\d+$/.test(candidateParam)?Number(candidateParam):-1;
 const handoff=!selected&&!params.get('intent')&&!!discoveryId&&Number.isSafeInteger(candidateIndex)&&candidateIndex>=0;
 const handoffRequest=useRef<{signature:string;id:string}|null>(null);
 const selectIntent=(item:intents.Intent)=>{setIntentId(item.id);setParams({intent:item.id},{replace:true});};
 useEffect(()=>{setIntentId(params.get('intent')||'');},[params.get('intent')]);
 useEffect(()=>{
  if(!handoff||!favorites.data)return;
  const item=favorites.data.items.find(row=>(row.discovery_id===discoveryId&&row.candidate_index===candidateIndex)||row.matches?.some(m=>m.discovery_id===discoveryId&&m.candidate_index===candidateIndex));
  if(item)selectIntent(item);
 },[handoff,discoveryId,candidateIndex,favorites.data]);
 const addTarget=useMutation({mutationFn:()=>{
  const signature=JSON.stringify([discoveryId,candidateIndex]);
  if(handoffRequest.current?.signature!==signature)handoffRequest.current={signature,id:crypto.randomUUID()};
  return intents.create({request_id:handoffRequest.current.id,discovery_id:discoveryId,candidate_index:candidateIndex});
 },retry:false,onSuccess:item=>{selectIntent(item);void cache.invalidateQueries({queryKey:['outreach-intents']});void cache.invalidateQueries({queryKey:['mentor-intents']});}});
 const target=favorites.data?.items.find(item=>item.id===intentId);
 const intentVersions=useQuery({queryKey:['mentor-intent-versions',target?.id],queryFn:()=>intents.versions(target!.id),enabled:!!target,retry:false});
 useEffect(()=>{if(target&&identityChanged(target))setUrls('');},[target?.id,target?.revision]);
 const restoreTarget=useMutation({mutationFn:()=>intents.edit(target!.id,{request_id:crypto.randomUUID(),expected_revision:target!.revision,preferences:{...target!.preferences,archived:false}}),retry:false,onSuccess:()=>{void cache.invalidateQueries({queryKey:['outreach-intents']});void cache.invalidateQueries({queryKey:['mentor-intents']});}});
 const history=useQuery({queryKey:['outreach-jobs'],queryFn:api.jobs});
 const current=useQuery({queryKey:['outreach-job',selected],queryFn:()=>api.job(selected),enabled:!!selected,retry:false,refetchInterval:q=>api.active(q.state.data)?3000:false});
 useEffect(()=>{if(current.data)requestAnimationFrame(()=>{resultRef.current?.focus({preventScroll:true});resultRef.current?.scrollIntoView({block:'start'});});},[current.data?.id]);
 const save=(job:api.Job)=>{cache.setQueryData(['outreach-job',job.id],job);void cache.invalidateQueries({queryKey:['outreach-jobs']});};
 const create=useMutation({mutationFn:()=>{const body={intent_id:intentId,paper_urls:urls.split(/\s+/).filter(Boolean),max_searches:maxSearches,max_pages:maxPages};const signature=JSON.stringify(body);if(pending.current?.signature!==signature)pending.current={signature,id:crypto.randomUUID()};return api.create({...body,request_id:pending.current.id});},retry:false,onSuccess:job=>{pending.current=null;save(job);setParams({job:job.id});}});
 const action=useMutation({mutationFn:(name:'cancel'|'resume')=>api.action(selected,name),retry:false,onSuccess:save});
 useEffect(()=>{if(current.data&&!api.active(current.data))void history.refetch();},[current.data?.status,current.data?.id]);
 return <div className="outreach-page">{!selected?<div className="outreach-start">
  <PageHead title="导师联系前准备" description="核对近期论文和项目，准备联系邮件。" actions={<><Link className="button button--secondary" to="/mentor-library">发现导师</Link><Link className="button button--secondary" to="/mentor-intents">意向导师</Link></>} />
  <OutreachSteps /><div className="outreach-start-layout"><Card className="outreach-setup">
{handoff&&favorites.data&&!favorites.data.items.some(row=>(row.discovery_id===discoveryId&&row.candidate_index===candidateIndex)||row.matches?.some(m=>m.discovery_id===discoveryId&&m.candidate_index===candidateIndex))&&<div className="outreach-handoff"><p>这位导师还没有加入意向导师</p><button type="button" className="button button--secondary" disabled={addTarget.isPending} onClick={()=>addTarget.mutate()}>加入意向导师并选中</button>{addTarget.isError&&<p role="alert">{intents.message(addTarget.error)}</p>}</div>}
   {target?.preferences.archived&&<div className="outreach-handoff"><p>这位导师已归档，请先恢复到意向名单。</p><button type="button" className="button button--secondary" disabled={restoreTarget.isPending} onClick={()=>restoreTarget.mutate()}>恢复到意向名单</button>{restoreTarget.isError&&<p role="alert">{intents.message(restoreTarget.error)}</p>}</div>}
   <IntentPicker items={favorites.data?.items.filter(item=>!item.preferences.archived||item.id===intentId)||[]} value={intentId} onChange={id=>{setIntentId(id);setUrls('');setParams(id?{intent:id}:{},{replace:true});}} loading={favorites.isPending}/>
   {target && <SavedLinks item={target} versions={intentVersions.data} versionsState={intentVersions.isFetching ? 'pending' : intentVersions.isError ? 'error' : intentVersions.isSuccess ? 'ready' : 'pending'} onRetry={() => { void intentVersions.refetch(); }} urls={urls} setUrls={setUrls} />}
   <label>论文或项目链接（可选）<textarea aria-label="论文或项目链接（可选）" name="paper-urls" autoComplete="off" spellCheck={false} rows={3} value={urls} maxLength={4000} onChange={e=>setUrls(e.target.value)} placeholder="每行一个院校、论文发布页或学术索引链接，最多3条…"/></label>
   <details><summary>本次检索范围</summary><div className="outreach-grid"><label>自动搜索次数<select aria-label="自动搜索次数" name="outreach-searches" value={maxSearches} onChange={e=>setMaxSearches(Number(e.target.value))}>{[0,1,2].map(n=><option key={n}>{n}</option>)}</select></label><label>最多新读取网页<select aria-label="最多新读取网页" name="outreach-pages" value={maxPages} onChange={e=>setMaxPages(Number(e.target.value))}>{[1,2,3,4].map(n=><option key={n}>{n}</option>)}</select></label></div></details>
   <div className="outreach-row"><button className="button button--primary" type="button" disabled={create.isPending||!caps.data?.ready||!target||target.preferences.archived} onClick={()=>create.mutate()}><Search size={16} aria-hidden="true"/>{create.isPending?'正在提交…':'核对论文和项目'}</button></div>
   {(caps.isError||favorites.isError)&&<p role="alert" className="outreach-error">来源或服务状态暂时无法读取。<button type="button" className="text-link" onClick={()=>{void caps.refetch();void favorites.refetch();}}>重新读取</button></p>}{caps.data?.ready===false&&<p role="status" className="muted">论文检索服务尚未配置，请联系管理员。</p>}{create.isError&&<p className="outreach-error" role="alert">{api.message(create.error)}</p>}
  </Card>
  <section className="card outreach-history page-section"><div className="page-section-head"><h2>准备记录</h2><button className="text-link" type="button" onClick={()=>history.refetch()}>刷新</button></div>{history.isPending?<p role="status">正在读取…</p>:history.isError?<p role="alert">{api.message(history.error)}</p>:history.data.length?<ul className="row-list">{history.data.map(j=>{const status=selected===j.id&&current.data?current.data.status:j.status;return <li key={j.id}><Link to={`?job=${j.id}`} aria-current={selected===j.id?'page':undefined}><strong>{j.target_name} · {j.school}</strong><span className="status-badge" data-status={status}>{api.states[status]}</span><time>{formatDate(j.created_at)}</time></Link></li>;})}</ul>:<p className="muted">还没有准备记录。</p>}</section>
 </div></div>:<div className="outreach-record"><PageHead title="导师联系前准备" description="核对导师的论文，写一封有依据的联系邮件。" /><Link className="back-link" to="/mentor-outreach">← 全部准备记录</Link><section className="outreach-main" ref={resultRef} tabIndex={-1} aria-label="导师联系准备结果">{current.isPending?<div role="status"><p>正在读取…</p><Skeleton height="var(--space-16)" /></div>:current.isError?<p role="alert">{api.message(current.error)}</p>:current.data&&<Preparation key={current.data.id} job={current.data} onChange={()=>{setParams({});void history.refetch();}} actions={<><div className="outreach-row">{api.active(current.data)&&<button type="button" className="button button--secondary" disabled={action.isPending||current.data.cancel_requested} onClick={()=>action.mutate('cancel')}>取消本次准备</button>}{current.data.can_resume&&<button type="button" className="button button--secondary" disabled={action.isPending} onClick={()=>action.mutate('resume')}>继续未完成的准备</button>}<button className="text-link" type="button" onClick={()=>current.refetch()}>读取最新进度</button></div>{action.isError&&<p role="alert" className="outreach-error">{api.message(action.error)}</p>}</>}/>}</section></div>}</div>;
}
