import {useEffect,useRef,useState} from 'react';
import {Link,useSearchParams} from 'react-router';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import Markdown from 'react-markdown';
import {Upload,Search,Save} from 'lucide-react';
import {files,upload,type SourceFile} from '../materials/api';
import {useAuth} from '../accounts/AuthProvider';
import {formatDate} from '../../shared/format';
import {xhsNoteHref} from '../../shared/xhsNoteUrl';
import {Dialog} from '../../shared/Dialog';
import * as api from './api';
import './reading.css';

function Preview({unit}:{unit:api.Unit}){
 const query=useQuery({queryKey:['reading-image',unit.id,unit.image_sha256],queryFn:()=>api.image(unit.id),enabled:unit.image_ready,retry:false});const [url,setUrl]=useState('');
 useEffect(()=>{if(!query.data)return;const created=URL.createObjectURL(query.data);setUrl(created);return()=>{URL.revokeObjectURL(created);setUrl('');};},[query.data]);
 if(!unit.image_ready)return <p className="muted">预览尚未生成。</p>;
 if(query.isError)return <p role="alert">{api.message(query.error)}</p>;
 return url?<figure><img src={url} loading="lazy" alt={`${unit.label}的来源预览，用于核对识别文字`} width={unit.width||900} height={unit.height||1200}/></figure>:<p role="status">正在读取预览…</p>;
}

// A summary quotes either the collected note text (T0) or a page's model transcription / manual revision,
// never the original image, so each quote names which text it came from and whether that page was checked.
function citationSource(job:api.Job,unitId:string){
 if(unitId==='T0')return '采集正文';
 const unit=job.units.find(u=>u.id===unitId);
 if(!unit)return '所选文字';
 return `${unit.label} · ${unit.corrected_text!==null?'修订稿':'识别稿'}${unit.reviewed?'':'（未核对）'}`;
}

function UnitView({unit,job,onSaved}:{unit:api.Unit;job:api.Job;onSaved:()=>void}){
 const auth=useAuth();const key=`baoyan.reading-review.${auth.user?.id}.${unit.id}`;
 const initial=useRef<{text:string;reviewed:boolean;revision:number}|null>(null);
 if(!initial.current){let value={text:unit.corrected_text??unit.text,reviewed:unit.reviewed,revision:unit.revision};try{const cached=JSON.parse(sessionStorage.getItem(key)||'null');if(cached&&typeof cached.text==='string'&&cached.text.length<=24000&&typeof cached.revision==='number')value=cached;}catch{/* Optional browser draft. */}initial.current=value;}
 const [text,setText]=useState(initial.current.text),[reviewed,setReviewed]=useState(initial.current.reviewed),[dirty,setDirty]=useState(false);
 useEffect(()=>{try{if(dirty)sessionStorage.setItem(key,JSON.stringify({text,reviewed,revision:initial.current!.revision}));}catch{/* Current form still holds input. */}},[text,reviewed,dirty,key]);
 useEffect(()=>{if(!dirty)return;const warn=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue='';};window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn);},[dirty]);
 const save=useMutation({mutationFn:()=>api.review(unit.id,{expected_revision:initial.current!.revision,corrected_text:text,reviewed}),retry:false,onSuccess:()=>{try{sessionStorage.removeItem(key);}catch{/* Server saved. */}setDirty(false);onSaved();}});
 return <details className="reading-unit" open={job.units.length===1}><summary>{unit.label} · {api.unitStates[unit.status]}{unit.reviewed?' · 已核对':''}</summary><div className="reading-unit-body">
  <div className="reading-preview"><Preview unit={unit}/></div>
  <div className="reading-transcript"><h3>识别结果</h3>{unit.text?<pre>{unit.text}</pre>:<p className="muted">还没有识别文字。</p>}{unit.uncertainties.length>0&&<ul className="reading-uncertainties">{unit.uncertainties.map((v,i)=><li key={i}>{v}</li>)}</ul>}{unit.error&&<p role="alert" className="reading-error">{api.message(unit.error)}</p>}{unit.layout_description&&<p>结构线索：{unit.layout_description}</p>}
   <label>对照原图后的修订<textarea name={`correction-${unit.id}`} value={text} rows={10} maxLength={24000} disabled={api.active(job)||save.isPending} onChange={e=>{setText(e.target.value);setDirty(true);}}/></label>
   <label className="reading-check"><input type="checkbox" checked={reviewed} disabled={api.active(job)||save.isPending} onChange={e=>{setReviewed(e.target.checked);setDirty(true);}}/>已对照原图核对</label>
   <div className="reading-actions"><button className="button button--secondary" type="button" disabled={api.active(job)||save.isPending||!unit.image_ready} onClick={()=>save.mutate()}><Save size={14} aria-hidden="true"/>{save.isPending?'正在保存…':'保存本页修订'}</button>{dirty&&<span className="muted">有未保存的修改</span>}</div>
   {save.isError&&<p className="reading-error" role="alert">{api.message(save.error)}</p>}{save.isSuccess&&<p role="status" className="reading-success">修订已保存。</p>}
  </div></div></details>;
}

export default function ReadingPage(){
 const cache=useQueryClient();const [params,setParams]=useSearchParams();const selected=params.get('job')||'';
 const [kind,setKind]=useState<'file'|'xhs'>(params.get('task')?'xhs':'file'),[fileId,setFileId]=useState(params.get('file')||''),[taskId,setTaskId]=useState(params.get('task')||''),[noteId,setNoteId]=useState(params.get('note')||''),[range,setRange]=useState('1'),[question,setQuestion]=useState('整理保研相关时间、要求与准备建议，保留出处与不确定性。');
 const [notice,setNotice]=useState(''),[confirmDelete,setConfirmDelete]=useState(false);const pending=useRef<{signature:string;id:string}|null>(null),summaryPending=useRef<{signature:string;id:string}|null>(null),exportPending=useRef<{signature:string;id:string}|null>(null);const detail=useRef<HTMLElement>(null);
 const capabilities=useQuery({queryKey:['reading-capabilities'],queryFn:api.capabilities});
 const sourceFiles=useQuery({queryKey:['reading-files'],queryFn:files});
 const info=useQuery({queryKey:['reading-file-info',fileId],queryFn:()=>api.fileInfo(fileId),enabled:kind==='file'&&!!fileId,retry:false});
 const xhs=useQuery({queryKey:['reading-xhs-info',taskId,noteId],queryFn:()=>api.xhsInfo(taskId,noteId),enabled:kind==='xhs'&&!!taskId&&!!noteId,retry:false});
 const history=useQuery({queryKey:['reading-jobs'],queryFn:api.jobs});
 const current=useQuery({queryKey:['reading-job',selected],queryFn:()=>api.job(selected),enabled:!!selected,retry:false,refetchInterval:q=>api.active(q.state.data)?2500:false});
 const data=current.data;
 const refresh=()=>{void cache.invalidateQueries({queryKey:['reading-job',selected]});void cache.invalidateQueries({queryKey:['reading-jobs']});};
 const saved=(job:api.Job)=>{cache.setQueryData(['reading-job',job.id],job);void cache.invalidateQueries({queryKey:['reading-jobs']});};
 const uploader=useMutation({mutationFn:upload,onSuccess:(file:SourceFile)=>{setKind('file');setFileId(file.id);void cache.invalidateQueries({queryKey:['reading-files']});void cache.invalidateQueries({queryKey:['materials']});setNotice('原文件已保存，可选择页图开始识别。');}});
 const start=useMutation({mutationFn:()=>{const body={source_kind:kind,file_id:kind==='file'?fileId:null,task_id:kind==='xhs'?taskId:null,note_id:kind==='xhs'?noteId:null,indices:api.indices(range)};const signature=JSON.stringify(body);if(pending.current?.signature!==signature)pending.current={signature,id:crypto.randomUUID()};return api.create({...body,request_id:pending.current.id});},retry:false,onSuccess:job=>{pending.current=null;saved(job);setParams({job:job.id});setNotice('任务已保存，识别在后台进行。');}});
 const action=useMutation({mutationFn:(name:'cancel'|'resume'|'retry-units')=>api.action(selected,name),retry:false,onSuccess:saved});
 const summary=useMutation({mutationFn:()=>{const body={expected_revision:data!.revision,question};const signature=JSON.stringify({id:selected,...body});if(summaryPending.current?.signature!==signature)summaryPending.current={signature,id:crypto.randomUUID()};return api.summarize(selected,{...body,request_id:summaryPending.current.id});},retry:false,onSuccess:job=>{summaryPending.current=null;saved(job);}});
 const exportFile=useMutation({mutationFn:()=>{const body={expected_revision:data!.revision};const signature=JSON.stringify({id:selected,...body});if(exportPending.current?.signature!==signature)exportPending.current={signature,id:crypto.randomUUID()};return api.exportFile(selected,{...body,request_id:exportPending.current.id});},retry:false,onSuccess:()=>{exportPending.current=null;void cache.invalidateQueries({queryKey:['materials']});void cache.invalidateQueries({queryKey:['reading-files']});setNotice('识别稿已存入材料库。');}});
 const remove=useMutation({mutationFn:()=>api.remove(selected),onSuccess:()=>{setConfirmDelete(false);setParams({});void cache.invalidateQueries({queryKey:['reading-jobs']});setNotice('识别记录已删除。');}});
 useEffect(()=>{if(data&&!api.active(data))void cache.invalidateQueries({queryKey:['reading-jobs']});},[data?.status,data?.id,cache]);
 useEffect(()=>{if(data)requestAnimationFrame(()=>{detail.current?.focus({preventScroll:true});detail.current?.scrollIntoView({block:'start'});});},[data?.id]);
 useEffect(()=>{summary.reset();exportFile.reset();action.reset();setNotice('');setConfirmDelete(false);},[selected]);
 const selectedInfo=kind==='file'?info:xhs;const retryable=data?.units.some(u=>u.status!=='succeeded'&&u.attempts<2);
 return <div className="reading-page">{!selected?<div className="page-narrow">
  <div className="page-head"><div><h1>图文与扫描件读取<span className="sub">识别图片和扫描页里的文字，核对后整理。</span></h1></div><div className="page-actions"><Link className="button button--secondary" to="/materials">返回材料库</Link></div></div>
  <div className="reading-setup"><div className="reading-fields"><label>来源<select autoComplete="off" name="source-kind" value={kind} onChange={e=>setKind(e.target.value as 'file'|'xhs')}><option value="file">材料库文件</option><option value="xhs">已有小红书采集记录</option></select></label>{kind==='file'?<label>原文件<select autoComplete="off" name="file" value={fileId} onChange={e=>setFileId(e.target.value)}><option value="">请选择文件</option>{sourceFiles.data?.map(file=><option key={file.id} value={file.id}>{file.filename}</option>)}</select></label>:<><label>采集任务编号<input name="task" autoComplete="off" spellCheck={false} value={taskId} maxLength={100} onChange={e=>setTaskId(e.target.value)}/></label><label>笔记编号<input name="note" autoComplete="off" spellCheck={false} value={noteId} maxLength={100} onChange={e=>setNoteId(e.target.value)}/></label></>}
   <label>所选页图编号<input name="indices" autoComplete="off" value={range} onChange={e=>setRange(e.target.value)} maxLength={80} placeholder="例如：1-3、5（最多8项）…"/></label></div>
   {selectedInfo.isPending&&((kind==='file'&&fileId)||(kind==='xhs'&&taskId&&noteId))&&<p role="status">正在检查来源…</p>}{selectedInfo.data&&<p className="reading-source">{selectedInfo.data.title} · 共{selectedInfo.data.total_units}{selectedInfo.data.unit_name}</p>}{selectedInfo.isError&&<p role="alert" className="reading-error">{api.message(selectedInfo.error)}</p>}
   <div className="reading-actions"><button className="button button--primary" type="button" disabled={start.isPending||!capabilities.data?.ready||!selectedInfo.data} onClick={()=>start.mutate()}><Search size={16} aria-hidden="true"/>{start.isPending?'正在提交…':'开始读取'}</button><label className="button button--secondary reading-upload"><Upload size={15} aria-hidden="true"/>{uploader.isPending?'正在上传…':'上传图片或PDF'}<input type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.gif" aria-label="上传待识别原文件" disabled={uploader.isPending} onChange={e=>{const file=e.target.files?.[0];if(file)uploader.mutate(file);e.currentTarget.value='';}}/></label></div>
   {capabilities.data?.ready===false&&<p className="muted">识别模型尚未配置。</p>}{capabilities.isError&&<p role="alert">服务状态读取失败。<button type="button" className="text-link" onClick={()=>capabilities.refetch()}>重试</button></p>}{sourceFiles.isError&&<p role="alert">文件列表读取失败。<button type="button" className="text-link" onClick={()=>sourceFiles.refetch()}>重试</button></p>}{start.isError&&<p className="reading-error" role="alert">{api.message(start.error)}</p>}{uploader.isError&&<p className="reading-error" role="alert">{api.message(uploader.error)}</p>}{notice&&<p className="reading-success" role="status">{notice}</p>}
  </div>
  <section className="reading-history page-section"><div className="page-section-head"><h2>读取记录</h2><button className="text-link" type="button" onClick={()=>history.refetch()}>刷新</button></div>{history.isPending?<p role="status">正在读取…</p>:history.isError?<p role="alert">{api.message(history.error)}</p>:history.data.length?<ul className="row-list">{history.data.map(job=>{const status=job.id===selected&&data?data.status:job.status;return <li key={job.id}><Link to={`?job=${job.id}`} aria-current={job.id===selected?'page':undefined}><strong>{job.title}</strong><span className="reading-row-count">{job.units.length}/{job.total_units}页图</span><span className="status-badge" data-status={status}>{api.states[status]}</span><time>{formatDate(job.created_at)}</time></Link></li>;})}</ul>:<p className="muted">还没有读取记录。</p>}</section>
 </div>:<div className="reading-record"><Link className="back-link" to="/reading">← 全部读取记录</Link><section className="reading-main" ref={detail} tabIndex={-1} aria-label="读取结果">{current.isPending?<p role="status">正在读取进度…</p>:current.isError?<p role="alert">{api.message(current.error)}</p>:data&&<>
  <div className="reading-record-head"><h2>{data.title}</h2>{data.source_url&&<a href={xhsNoteHref(data.source_url)??data.source_url} target="_blank" rel="noopener noreferrer">查看原笔记</a>}</div>
  <div className="reading-status" role="status"><strong>{api.states[data.status]}</strong><span>已选{data.units.length}/{data.total_units}页图 · 已识别{data.units.filter(u=>u.status==='succeeded').length}项{api.active(data)?` · ${data.operation==='summary'?'整理已读文字':'逐页逐图识别'}`:''}</span>{data.cancel_requested&&api.active(data)&&<span>正在取消…</span>}</div>
  <div className="reading-actions">{api.active(data)&&<button className="button button--secondary" type="button" disabled={action.isPending||data.cancel_requested} onClick={()=>action.mutate('cancel')}>取消本次处理</button>}{data.can_resume&&<button className="button button--secondary" type="button" disabled={action.isPending} onClick={()=>action.mutate('resume')}>{data.operation==='summary'?'重试文字整理':'继续未完成识别'}</button>}{!api.active(data)&&data.operation==='summary'&&retryable&&<button className="button button--secondary" type="button" disabled={action.isPending} onClick={()=>action.mutate('retry-units')}>重试未完成页图</button>}<button type="button" className="text-link" onClick={()=>current.refetch()}>读取最新进度</button></div>
  {data.error&&<p role="alert" className="reading-error">{api.message(data.error)}</p>}{action.isError&&<p role="alert" className="reading-error">{api.message(action.error)}</p>}{notice&&<p className="reading-success" role="status">{notice}</p>}
  <div className="reading-units">{data.units.map(unit=><UnitView key={`${unit.id}:${unit.revision}`} unit={unit} job={data} onSaved={refresh}/>)}</div>
  <section className="reading-organize page-section"><h2>整理与导出</h2><label>希望整理什么<textarea name="question" autoComplete="off" rows={3} maxLength={2000} value={question} disabled={api.active(data)} onChange={e=>setQuestion(e.target.value)}/></label>
   <div className="reading-actions"><button className="button button--primary" type="button" disabled={api.active(data)||summary.isPending} onClick={()=>summary.mutate()}>{summary.isPending?'正在提交…':'整理已读文字'}</button><button className="button button--secondary" type="button" disabled={api.active(data)||exportFile.isPending} onClick={()=>exportFile.mutate()}>{exportFile.isPending?'正在保存…':'存入材料库'}</button></div>
   {summary.isError&&<p role="alert" className="reading-error">{api.message(summary.error)}</p>}{exportFile.isError&&<p role="alert" className="reading-error">{api.message(exportFile.error)}</p>}{exportFile.data&&<p className="reading-success" role="status">已生成：{exportFile.data.filename}。<Link to="/materials">前往材料库</Link></p>}
   {data.summary&&<div className="reading-summary"><h3>整理结果</h3><Markdown skipHtml components={{img:()=>null,a:({children,href})=><a href={href} target="_blank" rel="noopener noreferrer">{children}</a>}}>{data.summary.body}</Markdown><h3>引用的文字线索</h3><ul className="reading-citations">{data.summary.citations.map((citation,i)=><li key={i}><strong>{citationSource(data,citation.unit_id)}</strong>：{citation.quote}</li>)}</ul>{data.summary.caveats.length>0&&<ul>{data.summary.caveats.map((v,i)=><li key={i}>{v}</li>)}</ul>}</div>}
  </section>
  <div className="reading-delete"><button className="text-link" type="button" disabled={api.active(data)} onClick={()=>setConfirmDelete(true)}>删除这份识别记录</button></div></>}</section></div>}
  <Dialog open={confirmDelete} onClose={()=>setConfirmDelete(false)} title="删除这份识别记录？"><p>本记录的转写、修订和图片缓存会永久删除。原始材料与已导出到材料库的文本各自保留。</p><div className="reading-actions"><button type="button" className="button button--secondary" onClick={()=>setConfirmDelete(false)}>保留记录</button><button type="button" className="button button--primary" disabled={remove.isPending} onClick={()=>remove.mutate()}>确认删除记录</button></div>{remove.isError&&<p role="alert">{api.message(remove.error)}</p>}</Dialog></div>;
}
