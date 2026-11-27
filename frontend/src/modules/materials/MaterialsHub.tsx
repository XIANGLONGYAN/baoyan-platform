import { useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { ChevronDown } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import * as applications from '../applications/api';
import { request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import * as api from './api';
import * as hub from './hubApi';
import { serviceForItem } from './library';
import { TemplateCards } from './resume/TemplateCards';
import type { components } from './api.generated';

type Project = applications.Project;
export const projectName = (p: Project) => [p.data.school, p.data.department, p.data.program].filter(Boolean).join(' ');
export function useProjects() {
  const { user } = useAuth();
  return useQuery({ queryKey: ['applications', 'materials-hub', user?.id], queryFn: applications.allProjects });
}
export function ProjectPicker({ value, onChange, projects, allowNew = false, disabled = false, label = '关联申请（可选）' }: {
  value: string; onChange: (value: string) => void; projects: Project[]; allowNew?: boolean; disabled?: boolean; label?: string;
}) {
  return <label>{label}<select aria-label={label} value={value} disabled={disabled} onChange={event => onChange(event.target.value)}>
    <option value="">{allowNew ? '选择申请' : '通用'}</option>{projects.map(p => <option key={p.id} value={p.id}>{projectName(p)}</option>)}
    {allowNew && <option value="new">新建申请</option>}
  </select></label>;
}
export function useRequestId() {
  const ref = useRef<{ fingerprint: string; id: string } | null>(null);
  return (body: unknown) => {
    const fingerprint = JSON.stringify(body);
    if (ref.current?.fingerprint !== fingerprint) ref.current = { fingerprint, id: crypto.randomUUID() };
    return ref.current.id;
  };
}
function PptCard({ template }: { template: components['schemas']['PptTemplate'] }) {
  const { user } = useAuth();
  const blob = useQuery({ queryKey: ['materials', user?.id, 'ppt-template-blob',template.id], queryFn: () => request<Blob>(`/materials/ppt/templates/${template.id}/preview`, { responseType:'blob' }) });
  const [src, setSrc] = useState('');
  // Browser object URLs are released with the owning template card.
  useBlobUrl(blob.data, setSrc);
  return <Link className="ppt-template hub-ppt-template" to={`/materials?view=new&kind=presentation&template=${template.id}`} aria-label={`用${template.name}新建 PPT`}>
    <span className="ppt-template-image">{src ? <img src={src} alt={`${template.name} PPT 示例`} /> : <span>{blob.isError ? '预览暂不可用' : '加载中…'}</span>}</span><span>{template.name}</span>
  </Link>;
}
import { useEffect } from 'react';
function useBlobUrl(blob: Blob | undefined, set: (value: string) => void) {
  useEffect(() => { if (!blob) return; const url = URL.createObjectURL(blob); set(url); return () => URL.revokeObjectURL(url); }, [blob]);
}
function serviceLabel(record: api.MaterialSummary) {
  return record.kind === 'resume' ? '简历' : record.kind === 'application_form' ? '申请表' : record.kind === 'presentation' && record.template ? 'PPT' : '智能材料';
}
export function MaterialsHub() {
  const { user } = useAuth();
  const cache = useQueryClient();
  const projects = useProjects();
  const docs = useQuery({ queryKey:['materials',user?.id,'documents'], queryFn:api.materials });
  const packages = useQuery({ queryKey:['materials',user?.id,'packages'], queryFn:api.packages });
  const templates = useQuery({ queryKey:['materials',user?.id,'ppt-templates'], queryFn:() => request<components['schemas']['PptTemplate'][]>('/materials/ppt/templates') });
  const [templateTab,setTemplateTab] = useState('resume');
  const [tab,setTab] = useState<string | null>(null);
  const [newMenu,setNewMenu] = useState(false);
  const [add,setAdd] = useState<'requirements'|'manual'|null>(null);
  const [query,setQuery] = useState('');
  const [application,setApplication] = useState('');
  const [error,setError] = useState('');
  const groups = projects.data?.filter(p => !p.data.archived && (p.data.checklist?.length ?? 0) > 0) ?? [];
  const active = tab ?? (groups.some(p => p.data.checklist?.some(i => !i.done)) ? 'pending' : 'made');
  const ready = !projects.isPending && !docs.isPending;
  const refreshed = () => { void cache.invalidateQueries({queryKey:['applications']}); void cache.invalidateQueries({queryKey:['materials',user?.id]}); };
  const associated = (record: api.MaterialSummary) => [...new Set([record.application_id,...(projects.data ?? []).filter(p => p.data.checklist?.some(i => i.material_id === record.id)).map(p => p.id)].filter((v): v is string => !!v))];
  const filtered = (docs.data ?? []).filter(d => (!query || d.title.toLocaleLowerCase().includes(query.toLocaleLowerCase())) && (!application || (application === 'general' ? !associated(d).length : associated(d).includes(application))));
  return <div className="materials-page materials-hub">
    <div className="page-head"><h1>申请材料<span className="sub">简历、PPT、申请表和各类其他材料，都能在这里完成。</span></h1></div>
    {error && <p role="alert" className="material-error">{error}</p>}
    <section aria-labelledby="hub-templates-title">
      <div className="page-section-head"><h2 id="hub-templates-title">模板库</h2></div>
      <div className="segmented hub-tabs" role="group" aria-label="模板类型">{[['resume','简历'],['ppt','PPT']].map(([key,label]) => <button type="button" key={key} aria-pressed={templateTab===key} onClick={()=>setTemplateTab(key)}>{label}</button>)}</div>
      {templateTab === 'resume' ? <TemplateCards link={id => `/materials?view=new&template=${id}`} /> : <div className="ppt-templates">{templates.isError ? <p role="alert">模板读取失败。</p> : templates.isPending ? <p role="status">正在读取模板…</p> : templates.data?.map(t => <PptCard key={t.id} template={t} />)}</div>}
    </section>
    <section className="page-section" aria-labelledby="make-title">
      <div className="page-section-head"><h2 id="make-title">制作材料</h2><div className="hub-new-menu"><button type="button" className="button button--primary" aria-expanded={newMenu} aria-label="新建 ▾" onClick={()=>setNewMenu(!newMenu)}>新建<ChevronDown size={16} aria-hidden="true" /></button>{newMenu && <div className="hub-menu" aria-label="新建材料">{[['resume','简历'],['presentation','PPT'],['application_form','申请表'],['smart','智能材料']].map(([kind,label])=><Link key={kind} to={`/materials?view=new&kind=${kind}`}>{label}</Link>)}</div>}</div></div>
      <div className="segmented hub-tabs" role="group" aria-label="制作状态">{[['pending','准备制作'],['made','已制作']].map(([key,label])=><button type="button" key={key} aria-pressed={active===key} onClick={()=>setTab(key)}>{label}</button>)}</div>
      {projects.isError && <p role="alert">申请读取失败。<button type="button" className="text-button" onClick={()=>projects.refetch()}>重试</button></p>}
      {!ready ? <p role="status">正在读取材料…</p> : active === 'pending' ? <>
        <div className="material-actions hub-list-actions"><button type="button" className="button button--secondary" onClick={()=>setAdd(add==='requirements'?null:'requirements')}>贴入学校要求</button><button type="button" className="text-button" onClick={()=>setAdd(add==='manual'?null:'manual')}>＋ 手动添加</button></div>
        {add && <AddRequirements key={add} mode={add} projects={projects.data ?? []} onSaved={()=>{setAdd(null);refreshed();}} />}
        {!groups.length && <p className="material-empty">还没有待制作的清单。</p>}
        {groups.map(p => <ApplicationGroup key={p.id} project={p} onChanged={refreshed} onError={value=>setError(api.materialError(value))} />)}
      </> : <>
        <div className="material-filters"><label className="material-filter-name"><span className="sr-only">搜索材料</span><input type="search" placeholder="搜索材料" value={query} onChange={e=>setQuery(e.target.value)} /></label><label><span className="sr-only">按申请筛选</span><select aria-label="按申请筛选" value={application} onChange={e=>setApplication(e.target.value)}><option value="">全部申请</option><option value="general">通用</option>{projects.data?.map(p=><option value={p.id} key={p.id}>{projectName(p)}</option>)}</select></label></div>
        {docs.isError ? <p role="alert">材料读取失败。</p> : !filtered.length ? <p className="material-empty">没有符合条件的材料。</p> : <ul className="row-list hub-made">{filtered.map(record => <li key={record.id}><div className="hub-made-main"><Link className="hub-document-name" to={`/materials?document=${record.id}`}>{record.title}</Link>{serviceLabel(record)==='智能材料' && <span className="hub-kind">{api.kinds[record.kind]}</span>}<span>{serviceLabel(record)}</span><span>{associated(record).map(id=>projects.data?.find(p=>p.id===id)).filter((p):p is Project=>!!p).map(projectName).join('、') || '通用'}</span><time>{formatDate(record.updated_at)}</time></div><CopyToApplication record={record} projects={projects.data??[]} onCopied={refreshed} /></li>)}</ul>}
        {!!packages.data?.length && <details className="hub-legacy"><summary>以前的材料包</summary><ul className="row-list">{packages.data.map(p=><li className="material-row" key={p.id}><span className="material-row-text">{p.title}</span><button type="button" className="text-button" onClick={()=>api.download(`packages/${p.id}/download`,p.title+'.zip').catch(v=>setError(api.materialError(v)))}>下载</button></li>)}</ul></details>}
      </>}
    </section>
  </div>;
}

function AddRequirements({ mode,projects,onSaved }: {mode:'manual'|'requirements';projects:Project[];onSaved:()=>void}) {
  const {user}=useAuth();
  const [application,setApplication]=useState(projects[0]?.id ?? 'new');
  const [school,setSchool]=useState('');
  const [text,setText]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const take=useRequestId();
  const created=useRef<Project|null>(null);
  const operation=useRef<{fingerprint:string;project:Project;requestId:string;data:applications.Data}|null>(null);
  const submit=async()=>{
    if(!user || busy)return;
    const owner=user.id;setBusy(true);setError('');
    try{
      const fingerprint=JSON.stringify([mode,application,school,text]);
      let attempt=operation.current?.fingerprint===fingerprint?operation.current:null;
      if(!attempt){
        let project=projects.find(p=>p.id===application);
        if(application==='new') {
          project=created.current ?? await request<Project>('/applications/projects',{method:'POST',expectedUser:owner,body:JSON.stringify({request_id:take(['create',school]),data:{...applications.blank(),school,checklist:[]}})});
          created.current=project;
        }
        if(!project)throw new Error('application');
        // Keep the exact snapshot and request after a lost response, including manual item IDs.
        project=await request<Project>(`/applications/projects/${project.id}`,{expectedUser:owner});
        const data=mode==='manual'?{...project.data,checklist:[...(project.data.checklist??[]),{id:crypto.randomUUID(),title:text,done:false,material_id:null,material_revision:null}]}:project.data;
        attempt={fingerprint,project,requestId:take([mode,project.id,project.revision,text]),data};
        operation.current=attempt;
      }
      const {project,requestId,data}=attempt;
      if(mode==='requirements')await hub.requirements(project.id,{expected_revision:project.revision,text,request_id:requestId},owner);
      else await request(`/applications/projects/${project.id}`,{method:'PATCH',expectedUser:owner,body:JSON.stringify({request_id:requestId,expected_revision:project.revision,data})});
      onSaved();
    }catch(value){setError(api.materialError(value));}finally{setBusy(false);}
  };
  return <form className="hub-add" onSubmit={e=>{e.preventDefault();void submit();}}><fieldset disabled={busy}>
    <ProjectPicker value={application} onChange={value=>{setApplication(value);created.current=null;}} projects={projects} allowNew label="申请" />
    {application==='new'&&<label>申请名称<input required value={school} maxLength={160} onChange={e=>{setSchool(e.target.value);created.current=null;}} /></label>}
    <label>{mode==='requirements'?'学校要求':'材料名称'}<textarea required rows={mode==='requirements'?6:2} maxLength={mode==='requirements'?12000:160} value={text} onChange={e=>setText(e.target.value)} /></label>
    {error&&<p role="alert" className="material-error">{error}</p>}
    <button type="submit" className="button button--primary" disabled={!application || !text.trim() || (application==='new'&&!school.trim())}>{busy?'处理中…':mode==='requirements'?'生成清单':'添加'}</button>
  </fieldset></form>;
}

function ApplicationGroup({project,onChanged,onError}:{project:Project;onChanged:()=>void;onError:(value:unknown)=>void}) {
  const {user}=useAuth();
  const [exporting,setExporting]=useState(false);
  const [busy,setBusy]=useState(false);
  const [adding,setAdding]=useState(false);
  const [title,setTitle]=useState('');
  const records=useQuery({queryKey:['materials',user?.id,'submission-exports',project.id],queryFn:()=>hub.exports(project.id)});
  const items=project.data.checklist??[];
  const edit=async(transform:(data:applications.Data)=>applications.Data)=>{
    if(!user||busy)return;
    const owner=user.id;setBusy(true);
    try{
      const latest=await request<Project>(`/applications/projects/${project.id}`,{expectedUser:owner});
      await request(`/applications/projects/${project.id}`,{method:'PATCH',expectedUser:owner,body:JSON.stringify({request_id:crypto.randomUUID(),expected_revision:latest.revision,data:transform(latest.data)})});onChanged();return true;
    }catch(value){onError(value);return false;}finally{setBusy(false);}
  };
  return <section className="hub-application" aria-label={projectName(project)}>
    <div className="page-section-head"><div><h3><Link to={`/applications?project=${project.id}`}>{projectName(project)}</Link></h3><p className="hub-progress">{project.data.deadline ? `${formatDate(project.data.deadline)}截止 · ` : ''}已完成 {items.filter(i=>i.done).length}/{items.length}</p></div><button type="button" className="button button--secondary" onClick={()=>setExporting(!exporting)}>导出提交文件</button></div>
    <ul className="row-list hub-checklist">{items.map(item=><li key={item.id}><label><input type="checkbox" aria-label={`完成：${item.title}`} checked={item.done} disabled={busy} onChange={e=>{const checked=e.target.checked;void edit(data=>({...data,checklist:data.checklist?.map(i=>i.id===item.id?{...i,done:checked}:i)}));}} /><span>{item.title}</span></label>{item.material_id&&<Link className="text-link" to={`/materials?document=${item.material_id}`}>打开材料</Link>}<Link className="button button--secondary" to={`/materials?view=new&kind=${serviceForItem(item.title)}&application=${project.id}&item=${item.id}`}>制作</Link></li>)}</ul>
    <button type="button" className="text-button hub-manual" onClick={()=>setAdding(!adding)}>＋ 手动添加</button>
    {adding&&<form className="material-actions" onSubmit={e=>{e.preventDefault();void edit(data=>({...data,checklist:[...(data.checklist??[]),{id:crypto.randomUUID(),title,done:false,material_id:null,material_revision:null}]})).then(saved=>{if(saved){setAdding(false);setTitle('');}});}}><label>材料名称<input required maxLength={160} value={title} onChange={e=>setTitle(e.target.value)} /></label><button className="button button--primary" disabled={busy||!title.trim()}>添加</button></form>}
    {exporting&&<SubmissionExport project={project} onBuilt={()=>{void records.refetch();}} />}
    {records.isError&&<p role="alert">导出记录读取失败。</p>}
    {!!records.data?.length&&<details className="hub-export-history"><summary>导出记录</summary><ul className="row-list">{records.data.map(r=><li className="material-row" key={r.id}><span className="material-row-text">{r.filename} · {formatDate(r.created_at)}</span><button className="text-button" type="button" onClick={()=>api.download(`submission/exports/${r.id}/download`,r.filename).catch(onError)}>下载</button></li>)}</ul></details>}
  </section>;
}

function SubmissionExport({project,onBuilt}:{project:Project;onBuilt:()=>void}) {
  const {user}=useAuth();const take=useRequestId();
  const [plan,setPlan]=useState<hub.Plan|null>(null);const [adjust,setAdjust]=useState('');const [format,setFormat]=useState<'pdf'|'zip'>('zip');
  const [result,setResult]=useState<hub.ExportRecord|null>(null);const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  const run=async(build:boolean)=>{
    if(!user||busy)return;const owner=user.id;setBusy(true);setError('');
    try{
      if(build&&plan){const body={plan_id:plan.id,format};const saved=await hub.build({...body,request_id:take(['build',body])},owner);setResult(saved);onBuilt();}
      else{const body={instruction:adjust};const next=await hub.plan(project.id,{...body,request_id:take(['plan',project.id,body])},owner);setPlan(next);setFormat(next.format);setResult(null);}
    }catch(value){setError(api.materialError(value));}finally{setBusy(false);}
  };
  return <div className="hub-export" aria-label="提交文件计划">
    <label>调整要求<textarea placeholder="例如：简历放在最前面，合并为 PDF" rows={2} maxLength={2000} value={adjust} disabled={busy} onChange={e=>setAdjust(e.target.value)} /></label>
    <button type="button" className="button button--secondary" disabled={busy} onClick={()=>void run(false)}>{busy&&!plan?'正在整理…':plan?'重新生成计划':'生成提交计划'}</button>
    {error&&<p className="material-error" role="alert">{error}</p>}
    {plan&&<><h3>包含哪些</h3>{plan.entries.length?<ol>{plan.entries.map((e,i)=><li key={i}>{e.name}</li>)}</ol>:<p>暂无可用材料。</p>}<h3>缺哪些</h3>{(plan.missing??[]).length?<ul>{(plan.missing??[]).map((m,i)=><li key={i}>{m}</li>)}</ul>:<p>没有缺失材料。</p>}
      <div className="material-actions"><label>导出格式<select aria-label="导出格式" value={format} disabled={busy} onChange={e=>setFormat(e.target.value as typeof format)}><option value="zip">ZIP</option><option value="pdf">合并 PDF</option></select></label><button type="button" className="button button--primary" disabled={busy||!plan.entries.length} onClick={()=>void run(true)}>{busy?'正在制作…':'制作提交文件'}</button></div></>}
    {result&&<div role="status" className="material-actions"><span>提交文件已生成。</span><button type="button" className="text-button" onClick={()=>api.download(`submission/exports/${result.id}/download`,result.filename).catch(v=>setError(api.materialError(v)))}>下载提交文件</button></div>}
  </div>;
}

function CopyToApplication({record,projects,onCopied}:{record:api.MaterialSummary;projects:Project[];onCopied:()=>void}) {
  const {user}=useAuth();const take=useRequestId();const [opened,setOpened]=useState(false);const [target,setTarget]=useState('');const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [done,setDone]=useState(false);
  const copy=async()=>{if(!user||!target||busy)return;const owner=user.id;setBusy(true);setError('');try{const body={application_id:target,source_revision:record.revision,title:record.title};await hub.copy(record.id,{...body,request_id:take(body)},owner);setDone(true);onCopied();}catch(value){setError(api.materialError(value));}finally{setBusy(false);}};
  return <div className="hub-copy"><button type="button" className="text-button" onClick={()=>setOpened(!opened)}>复制给另一个申请</button>{opened&&<div className="material-actions"><ProjectPicker value={target} onChange={setTarget} projects={projects} disabled={busy} label="复制到申请" /><button type="button" className="button button--secondary" disabled={!target||busy} onClick={()=>void copy()}>复制</button>{done&&<span role="status">已复制。</span>}{error&&<p role="alert">{error}</p>}</div>}</div>;
}
