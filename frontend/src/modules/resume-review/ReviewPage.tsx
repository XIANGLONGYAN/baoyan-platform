import {useEffect,useRef,useState,type ReactNode} from 'react';
import {Link,useSearchParams} from 'react-router';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Check,FilePenLine,Upload} from 'lucide-react';
import {useAuth} from '../accounts/AuthProvider';
import {getIntake} from '../profile-intake/api';
import * as materials from '../materials/api';
import {Dialog} from '../../shared/Dialog';
import {formatDate} from '../../shared/format';
import * as api from './api';
import './review.css';

function SuggestionCard({item,job,onSaved}:{item:api.Suggestion;job:api.Job;onSaved:(job:api.Job)=>void}){
 const auth=useAuth();const key=`baoyan.revision-draft.${auth.user?.id}.${job.id}.${item.id}`;
 const [initial]=useState(()=>{try{const value=sessionStorage.getItem(key);return value!==null&&value.length<=4000?value:null;}catch{return null;}});
 const [text,setText]=useState(initial??item.edited_replacement??item.replacement),[confirmed,setConfirmed]=useState(false),[dirty,setDirty]=useState(initial!==null);
 useEffect(()=>{try{if(dirty)sessionStorage.setItem(key,text);}catch{/* Current editing remains available. */}},[text,dirty,key]);
 useEffect(()=>{if(!dirty)return;const warn=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue='';};window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn);},[dirty]);
 const save=useMutation({mutationFn:(decision:'accepted'|'rejected'|'pending')=>api.choice(job.id,item.id,{expected_revision:job.revision,decision,edited_replacement:text!==item.replacement?text:null,facts_confirmed:decision==='accepted'&&confirmed}),retry:false,onSuccess:row=>{setDirty(false);try{sessionStorage.removeItem(key);}catch{/* Server saved. */}onSaved(row);}});
 return <article className="review-suggestion">
  <div className="review-suggestion-head"><h3>原文第{item.block_id}条</h3><span className="review-decision" data-decision={item.decision}>{api.decisions[item.decision]}</span></div>
  <div className="review-comparison"><section><h4>原文</h4><pre>{item.before}</pre></section><section><label>建议替换文字<textarea name={`suggestion-${item.id}`} rows={4} value={text} maxLength={4000} onChange={e=>{setText(e.target.value);setConfirmed(false);setDirty(true);}}/></label></section></div>
  <p className="review-reason">{item.reason}</p>
  {(item.basis.length>0||item.questions.length>0)&&<details className="review-basis"><summary>修改依据与待补项</summary><ul>{item.basis.map((basis,i)=>{const fact=job.evidence.find(e=>e.id===basis.evidence_id);return <li key={i}><strong>{fact?.source||basis.evidence_id}</strong><small>{fact?.role==='target_time'?'目标入学年份':fact?.role==='preference'?'意愿或偏好':fact?.confirmed?'已确认':'待核对'}</small><p>{basis.quote}</p></li>;})}{item.questions.map((q,i)=><li key={`question-${i}`}>{q}</li>)}</ul></details>}
  {!!item.warnings?.length&&<ul className="review-warnings">{item.warnings.map((w,i)=><li key={i}>{w}</li>)}</ul>}
  <label className="review-check"><input type="checkbox" checked={confirmed} disabled={save.isPending} onChange={e=>setConfirmed(e.target.checked)}/>我已核对本条的事实、时态、数值与个人贡献</label>
  <div className="review-actions"><button type="button" className="button button--primary" disabled={!confirmed||save.isPending||api.active(job)} onClick={()=>save.mutate('accepted')}><Check size={15} aria-hidden="true"/>{save.isPending?'正在保存选择…':item.decision==='accepted'?'更新本条选择':'选用本条'}</button><button type="button" className="button button--secondary" disabled={save.isPending||api.active(job)} onClick={()=>save.mutate('rejected')}>不采用</button>{item.decision!=='pending'&&<button type="button" className="text-button" disabled={save.isPending} onClick={()=>save.mutate('pending')}>撤回选择</button>}{dirty&&<span className="review-muted">有未保存的修改</span>}</div>
  {save.isError&&<p className="review-error" role="alert">{api.message(save.error)}</p>}
 </article>;
}

function Result({job,actions,onSaved,onDeleted}:{job:api.Job;actions:ReactNode;onSaved:(row:api.Job)=>void;onDeleted:()=>void}){
 const cache=useQueryClient();const [title,setTitle]=useState(job.title.slice(0,190)+' · 目标版'),[mode,setMode]=useState<'copy'|'new_version'>('copy'),[confirmed,setConfirmed]=useState(false),[deleting,setDeleting]=useState(false);const pending=useRef<{signature:string;id:string}|null>(null);
 const preview=useQuery({queryKey:['resume-review-preview',job.id,job.revision],queryFn:()=>api.preview(job.id)});
 const save=useMutation({mutationFn:()=>{const body={expected_revision:job.revision,mode,title,facts_confirmed:true as const};const signature=JSON.stringify(body);if(pending.current?.signature!==signature)pending.current={signature,id:crypto.randomUUID()};return api.apply(job.id,{...body,request_id:pending.current.id});},retry:false,onSuccess:()=>{pending.current=null;setConfirmed(false);void cache.invalidateQueries({queryKey:['materials']});void cache.invalidateQueries({queryKey:['review-materials']});void cache.invalidateQueries({queryKey:['review-versions',job.request.document_id]});}});
 const remove=useMutation({mutationFn:()=>api.remove(job.id),onSuccess:()=>{setDeleting(false);onDeleted();}});
 const accepted=job.suggestions.filter(s=>s.decision==='accepted');
 const choose=(row:api.Job)=>{save.reset();setConfirmed(false);onSaved(row);};
 return <>
  <div className="page-head"><div><h1>{job.title}</h1></div><div className="page-actions"><Link className="button button--secondary" to={`/materials?document=${job.request.document_id}`}>查看原简历</Link>{actions}</div></div>
  <p className="review-status" role="status"><span className="status-badge" data-status={job.status}>{api.statuses[job.status]}</span><span>{job.suggestions.length} 条建议 · 已选用 {accepted.length} 条</span></p>
  {job.error&&<p className="review-error" role="alert">{api.message(job.error)}</p>}
  {job.questions.length>0&&<section className="review-questions"><h2>需要补证或进一步核对</h2><ul>{job.questions.map((q,i)=><li key={i}>{q}</li>)}</ul></section>}
  <section className="review-suggestions" aria-label="逐条建议">{job.suggestions.length?job.suggestions.map(s=><SuggestionCard key={s.id} item={s} job={job} onSaved={choose}/>):<p className="review-muted">{api.active(job)?'正在分析原文与依据…':'本次没有可直接选用的修改。'}</p>}</section>
  <section className="page-section review-preview"><div className="page-section-head"><h2>汇总与保存</h2></div>
   {preview.isPending?<p role="status">正在汇总…</p>:preview.isError?<p role="alert" className="review-error">{api.message(preview.error)}</p>:<><details className="review-diffs"><summary>查看已选修改的差异</summary>{Object.entries(preview.data.diffs).map(([id,parts])=><p className="review-diff" key={id}>{parts.map((p,i)=>p.kind==='added'?<ins key={i}>{p.text}</ins>:p.kind==='removed'?<del key={i}>{p.text}</del>:<span key={i}>{p.text}</span>)}</p>)}</details><pre>{preview.data.body}</pre></>}
   <div className="review-grid"><label>保存后的材料标题<input name="revised-title" autoComplete="off" value={title} maxLength={200} onChange={e=>{setTitle(e.target.value);setConfirmed(false);}}/></label><label>保存方式<select name="revision-mode" value={mode} onChange={e=>{setMode(e.target.value as 'copy'|'new_version');setConfirmed(false);save.reset();}}><option value="copy">另存为目标版简历</option><option value="new_version">存为原简历的新版本</option></select></label></div>
   <label className="review-check"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>我已核对汇总结果，确认保存所选改动</label>
   <div className="review-actions"><button className="button button--primary" type="button" disabled={!accepted.length||!confirmed||!title.trim()||save.isPending||api.active(job)||preview.isError||preview.isPending||!preview.data} onClick={()=>save.mutate()}>{save.isPending?'正在保存版本…':'保存所选修改'}</button></div>
   {save.isError&&<p role="alert" className="review-error">{api.message(save.error)}</p>}{save.data&&<p className="review-success" role="status">已保存《{save.data.title}》。<Link to={`/materials?document=${save.data.id}`}>继续编辑和导出</Link></p>}
  </section>
  <div className="review-footer"><details><summary>查看完整原文</summary><pre>{job.original_body}</pre></details><button type="button" className="text-button review-delete" disabled={api.active(job)} onClick={()=>setDeleting(true)}>删除本次修改记录</button></div>
  <Dialog open={deleting} onClose={()=>setDeleting(false)} title="删除本次修改记录？"><p>本记录的原文快照、建议与选择会删除，材料库中的原简历和已保存版本独立保留。</p><div className="review-actions"><button type="button" className="button button--secondary" onClick={()=>setDeleting(false)}>保留记录</button><button type="button" className="button button--primary" disabled={remove.isPending} onClick={()=>remove.mutate()}>确认删除记录</button></div>{remove.isError&&<p role="alert">{api.message(remove.error)}</p>}</Dialog>
 </>;
}

export default function ReviewPage(){
 const cache=useQueryClient();const [params,setParams]=useSearchParams();const selected=params.get('job')||'';
 const [documentId,setDocumentId]=useState(params.get('document')||''),[revision,setRevision]=useState(Number(params.get('revision')||0)),[requirements,setRequirements]=useState(''),[language,setLanguage]=useState<'zh'|'en'>('zh'),[selectedBlocks,setSelectedBlocks]=useState<number[]>([]),[onlySelected,setOnlySelected]=useState(false),[blockPage,setBlockPage]=useState(0),[fileId,setFileId]=useState(''),[importTitle,setImportTitle]=useState('我的学术简历');
 const pending=useRef<{signature:string;id:string}|null>(null),importPending=useRef<{signature:string;id:string}|null>(null),resultRef=useRef<HTMLElement>(null);
 const caps=useQuery({queryKey:['review-capabilities'],queryFn:materials.capabilities});
 const documents=useQuery({queryKey:['review-materials'],queryFn:materials.materials});
 const files=useQuery({queryKey:['review-files'],queryFn:materials.files});
 const versions=useQuery({queryKey:['review-versions',documentId],queryFn:()=>materials.versions(documentId),enabled:!!documentId});
 const selectedRevision=revision||documents.data?.find(d=>d.id===documentId)?.revision||0;
 const source=useQuery({queryKey:['review-source',documentId,selectedRevision],queryFn:()=>api.source(documentId,selectedRevision),enabled:!!documentId&&!!selectedRevision,retry:false});
 const profiles=useQuery({queryKey:['profile-intake'],queryFn:()=>getIntake()});
 const history=useQuery({queryKey:['resume-reviews'],queryFn:api.jobs});
 const current=useQuery({queryKey:['resume-review',selected],queryFn:()=>api.job(selected),enabled:!!selected,retry:false,refetchInterval:q=>api.active(q.state.data)?2500:false});
 const save=(row:api.Job)=>{cache.setQueryData(['resume-review',row.id],row);void cache.invalidateQueries({queryKey:['resume-reviews']});};
 const start=useMutation({mutationFn:()=>{const body={document_id:documentId,document_revision:selectedRevision,profile_revision:profiles.data?.latest?.profile_revision||0,requirements,language,block_ids:onlySelected?selectedBlocks:[]};const signature=JSON.stringify(body);if(pending.current?.signature!==signature)pending.current={signature,id:crypto.randomUUID()};return api.create({...body,request_id:pending.current.id});},retry:false,onSuccess:row=>{pending.current=null;save(row);setParams({job:row.id});}});
 const importer=useMutation({mutationFn:()=>{const body={file_id:fileId,title:importTitle};const signature=JSON.stringify(body);if(importPending.current?.signature!==signature)importPending.current={signature,id:crypto.randomUUID()};return api.importFile({...body,request_id:importPending.current.id});},retry:false,onSuccess:doc=>{importPending.current=null;setDocumentId(doc.id);setRevision(1);setSelectedBlocks([]);void documents.refetch();void cache.invalidateQueries({queryKey:['materials']});}});
 const uploader=useMutation({mutationFn:materials.upload,onSuccess:file=>{setFileId(file.id);setImportTitle(file.filename.replace(/\.[^.]+$/,'')||'我的学术简历');void files.refetch();}});
 const action=useMutation({mutationFn:(name:'cancel'|'resume')=>api.action(selected,name),retry:false,onSuccess:save});
 useEffect(()=>{if(current.data&&!api.active(current.data))void history.refetch();},[current.data?.status,current.data?.id]);
 useEffect(()=>{if(current.data)requestAnimationFrame(()=>{resultRef.current?.focus({preventScroll:true});resultRef.current?.scrollIntoView({block:'start'});});},[current.data?.id]);
 const sourceChange=(id:string)=>{setDocumentId(id);setRevision(0);setSelectedBlocks([]);setBlockPage(0);};
 if(selected)return <div className="review-page page-narrow"><Link className="back-link" to="/resume-review">← 全部修改记录</Link>
  <section className="review-main" ref={resultRef} tabIndex={-1} aria-label="简历修改结果">{current.isPending?<p role="status">正在读取…</p>:current.isError?<p role="alert" className="review-error">{api.message(current.error)}</p>:current.data&&<>
   {action.isError&&<p role="alert" className="review-error">{api.message(action.error)}</p>}
   <Result key={current.data.id} job={current.data} onSaved={save} onDeleted={()=>{setParams({});void history.refetch();}} actions={<>{api.active(current.data)&&<button type="button" className="button button--secondary" disabled={action.isPending||current.data.cancel_requested} onClick={()=>action.mutate('cancel')}>取消本次分析</button>}{current.data.can_resume&&<button type="button" className="button button--secondary" disabled={action.isPending} onClick={()=>action.mutate('resume')}>继续未完成的分析</button>}<button type="button" className="button button--ghost" onClick={()=>current.refetch()}>读取最新记录</button></>}/>
  </>}</section>
 </div>;
 return <div className="review-page page-narrow">
  <div className="page-head"><div><h1>简历修改<span className="sub">按目标逐条给出建议，由你决定改哪一处。</span></h1></div></div>
  <section className="review-setup" aria-label="选择这次要修改的简历">
   <div className="review-grid"><label>材料库中的学术简历<select name="review-document" value={documentId} onChange={e=>sourceChange(e.target.value)}><option value="">请选择学术简历</option>{documents.data?.filter(d=>d.kind==='resume').map(d=><option key={d.id} value={d.id}>{d.title} · 最新v{d.revision}</option>)}</select></label><label>固定原文版本<select name="review-source-version" value={selectedRevision} onChange={e=>{setRevision(Number(e.target.value));setSelectedBlocks([]);setBlockPage(0);}}>{!versions.data?.length&&<option value={0}>先选择简历</option>}{versions.data?.map(v=><option key={v.revision} value={v.revision}>原文v{v.revision}</option>)}</select></label><label>建议语言<select name="review-language" value={language} onChange={e=>setLanguage(e.target.value as 'zh'|'en')}><option value="zh">中文</option><option value="en">英文</option></select></label></div>
   <label>目标院校、项目或本次修改要求<textarea name="resume-requirements" autoComplete="off" rows={3} maxLength={4000} value={requirements} onChange={e=>setRequirements(e.target.value)} placeholder="例如：申请社会学研究项目，突出本人贡献与方法准备，保留尚未完成的状态…"/></label>
   <details className="review-more"><summary>指定条目范围（可选）</summary><label className="review-check"><input type="checkbox" checked={onlySelected} onChange={e=>setOnlySelected(e.target.checked)}/>只分析选定的条目，最多30条</label>{source.data&&<><p className="review-muted">共{source.data.blocks.length}条，已选{selectedBlocks.length}条</p>{source.data.blocks.slice(blockPage*20,(blockPage+1)*20).map(block=><label className="review-check review-block" key={block.id}><input type="checkbox" checked={selectedBlocks.includes(block.id)} disabled={!onlySelected||(!selectedBlocks.includes(block.id)&&selectedBlocks.length>=30)} onChange={()=>setSelectedBlocks(ids=>ids.includes(block.id)?ids.filter(i=>i!==block.id):[...ids,block.id])}/><span>{block.id} · {block.text}</span></label>)}<div className="review-actions"><button type="button" className="text-button" disabled={blockPage===0} onClick={()=>setBlockPage(n=>n-1)}>上一页条目</button><button type="button" className="text-button" disabled={(blockPage+1)*20>=source.data.blocks.length} onClick={()=>setBlockPage(n=>n+1)}>下一页条目</button></div></>}</details>
   <details className="review-more"><summary>从已上传原文件建成可编辑简历</summary><label>原文件<select name="import-resume-file" value={fileId} onChange={e=>setFileId(e.target.value)}><option value="">选择已提取文字的原文件</option>{files.data?.map(f=><option disabled={!f.text.trim()} key={f.id} value={f.id}>{f.filename}{!f.text.trim()?'（尚无文字）':''}</option>)}</select></label><label>新建简历标题<input name="import-resume-title" autoComplete="off" maxLength={200} value={importTitle} onChange={e=>setImportTitle(e.target.value)}/></label>{files.data?.find(f=>f.id===fileId)?.parse_warning&&<p className="review-muted">{files.data.find(f=>f.id===fileId)?.parse_warning}</p>}<div className="review-actions"><button type="button" className="button button--secondary" disabled={!fileId||!importTitle.trim()||importer.isPending} onClick={()=>importer.mutate()}>{importer.isPending?'正在导入…':'从提取文字新建简历'}</button><label className="button button--secondary review-upload"><Upload size={15} aria-hidden="true"/>上传原文件<input type="file" accept=".pdf,.docx,.pptx,.txt,.md" aria-label="上传简历原文件" disabled={uploader.isPending} onChange={e=>{const file=e.target.files?.[0];if(file)uploader.mutate(file);e.currentTarget.value='';}}/></label></div>{importer.isError&&<p role="alert" className="review-error">{api.message(importer.error)}</p>}{uploader.isError&&<p role="alert" className="review-error">{api.message(uploader.error)}</p>}{importer.data&&<p role="status" className="review-success">已导入《{importer.data.title}》。</p>}</details>
   <div className="review-actions review-start"><button type="button" className="button button--primary" disabled={start.isPending||!source.data||!profiles.data?.latest||!caps.data?.generation_ready||onlySelected&&!selectedBlocks.length} onClick={()=>start.mutate()}><FilePenLine size={16} aria-hidden="true"/>{start.isPending?'正在提交…':'生成逐条建议'}</button>{!profiles.isPending&&!profiles.isError&&!profiles.data?.latest&&<span>先完善<Link to="/profile">个人资料</Link>。</span>}</div>
   {caps.data?.generation_ready===false&&<p className="review-muted" role="status">模型尚未配置，可先导入原文或手工编辑材料。</p>}{source.isError&&<p role="alert" className="review-error">{api.message(source.error)}</p>}{start.isError&&<p role="alert" className="review-error">{api.message(start.error)}</p>}
   {(documents.isError||profiles.isError||files.isError||caps.isError)&&<p role="alert">输入资料读取失败。<button type="button" className="text-button" onClick={()=>{void documents.refetch();void profiles.refetch();void files.refetch();void caps.refetch();}}>重试</button></p>}
  </section>
  <section className="page-section review-history"><div className="page-section-head"><h2>修改记录</h2><button type="button" className="text-button" onClick={()=>history.refetch()}>刷新</button></div>{history.isPending?<p role="status">正在读取…</p>:history.isError?<p role="alert">{api.message(history.error)}</p>:history.data.length?<ul className="row-list">{history.data.map(row=><li key={row.id}><Link to={`?job=${row.id}`} aria-current={row.id===selected?'page':undefined}><strong>{row.title}</strong><span>{api.statuses[row.status]}</span><time>{formatDate(row.created_at)}</time></Link></li>)}</ul>:<p className="review-muted">还没有修改记录。</p>}</section>
 </div>;
}
