import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useAuth } from '../accounts/AuthProvider';
import * as applications from '../applications/api';
import { ApiError, request } from '../../shared/http';
import { getIntake } from '../profile-intake/api';
import * as api from './api';
import * as hub from './hubApi';
import { kindForItem, serviceForItem } from './library';
import { TemplateCards } from './resume/TemplateCards';
import { isTemplate, normalize } from './resume/model';
import * as ppt from './ppt/api';
import { Templates } from './ppt/Templates';
import * as forms from './forms/api';
import type { components } from './api.generated';

export const projectName = (p: applications.Project) => [p.data.school, p.data.department, p.data.program].filter(Boolean).join(' ');
export function useProjects() {
  const { user } = useAuth();
  return useQuery({ queryKey: ['applications', 'materials-hub', user?.id], queryFn: applications.allProjects });
}
export function ProjectPicker({ value, onChange, projects, disabled = false, label = '关联申请（可选）' }: {
  value: string; onChange: (value: string) => void; projects: applications.Project[]; allowNew?: boolean; disabled?: boolean; label?: string;
}) {
  return <label>{label}<select aria-label={label} value={value} disabled={disabled} onChange={e => onChange(e.target.value)}><option value="">通用</option>{projects.map(p => <option key={p.id} value={p.id}>{projectName(p)}</option>)}</select></label>;
}
export function useRequestId() {
  const ref = useRef<{ fingerprint: string; id: string } | null>(null);
  return (body: unknown) => {
    const fingerprint = JSON.stringify(body);
    if (ref.current?.fingerprint !== fingerprint) ref.current = { fingerprint, id: crypto.randomUUID() };
    return ref.current.id;
  };
}
export const choices = [['resume', '简历'], ['presentation', 'PPT'], ['application_form', '申请表'], ['statement', '个人陈述'], ['research_plan', '研究计划'], ['outreach', '套磁邮件'], ['introduction', '自我介绍'], ['recommender_brief', '推荐人提纲'], ['submission_package', '提交文件包'], ['custom', '其他']] as const;

export function MaterialTemplates() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const templatePath = (kind: string, id: string) => { const next = new URLSearchParams(params); next.delete('tab'); next.set('view', 'new'); next.set('kind', kind); next.set('template', id); return `/materials?${next}`; };
  const [tab, setTab] = useState(params.get('tab') === 'ppt' ? 'ppt' : 'resume');
  const choosePpt = (id: ppt.TemplateId) => { navigate(templatePath('presentation', id)); };
  return <div className="materials-page material-template-library">
    <Link className="back-link" to="/materials">← 材料制作</Link>
    <div className="page-head"><h1>模板库<span className="sub">选择简历或 PPT 的版式。</span></h1></div>
    <div className="segmented" role="group" aria-label="模板类型">{[['resume', '简历'], ['ppt', 'PPT']].map(([key, label]) => <button type="button" key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}</div>
    {tab === 'resume' ? <TemplateCards link={id => templatePath('resume', id)} /> : <Templates value="ppt-classic" onChoose={choosePpt} />}
  </div>;
}

export function MaterialsHub({ onOpened }: { onOpened: (record: api.Material) => void }) {
  const { user } = useAuth();
  const owner = user!.id;
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const templateParams = new URLSearchParams();
  for (const key of ['application', 'item']) if (params.get(key)) templateParams.set(key, params.get(key)!);
  const templateLibrary = '/materials/templates' + (templateParams.size ? `?${templateParams}` : '');
  const application = params.get('application');
  const item = params.get('item');
  const project = useQuery({ queryKey: ['material-application', owner, application], queryFn: () => request<applications.Project>(`/applications/projects/${application}`, { expectedUser: owner }), enabled: !!application });
  const currentResume = useQuery({ queryKey: ['materials', owner, 'current-resume'], queryFn: () => request<api.SourceFile | null>('/materials/current-resume', { expectedUser: owner }) });
  const itemTitle = project.data?.data.checklist?.find(i => i.id === item)?.title || '';
  const service = serviceForItem(itemTitle);
  const inferred = kindForItem(itemTitle) || (service === 'smart' ? 'custom' : service);
  const initialKind = ppt.isTemplate(params.get('template')) ? 'presentation' : isTemplate(params.get('template')) ? 'resume' : params.get('kind');
  const [chosen, setChosen] = useState<string | null>(initialKind === 'smart' ? null : initialKind);
  const kind = chosen || (application ? inferred : initialKind === 'smart' ? 'custom' : 'resume');
  const [requirement, setRequirement] = useState<string | null>(null);
  const requirements = requirement ?? project.data?.data.material_requirements ?? '';
  const [custom, setCustom] = useState(initialKind === 'smart' ? '其他材料' : '');
  const profile = useQuery({ queryKey: ['material-profile', owner], queryFn: () => getIntake(undefined, owner) });
  useEffect(() => {
    if (initialKind === 'smart' && itemTitle && inferred === 'custom') setCustom(value => value === '其他材料' ? itemTitle : value);
  }, [initialKind, itemTitle, inferred]);
  const [profileChoice, setProfileChoice] = useState<boolean | null>(null);
  const useProfile = profileChoice ?? !!profile.data?.latest;
  const showProfileChoice = !['application_form', 'submission_package'].includes(kind);
  const [basedOnResume, setBasedOnResume] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [selectedForm, setSelectedForm] = useState('');
  const formTemplates = useQuery({ queryKey: ['materials', owner, 'form-templates'], queryFn: () => forms.templates('', owner), enabled: kind === 'application_form' });
  const [purpose, setPurpose] = useState<NonNullable<ppt.Generate['purpose']>>('面试自我介绍');
  const [duration, setDuration] = useState<3 | 5 | 8>(5);
  const [started, setStarted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const requestIds = useRef(new Map<string, string>());
  const take = (key: string) => { if (!requestIds.current.has(key)) requestIds.current.set(key, crypto.randomUUID()); return requestIds.current.get(key)!; };
  const draft = useRef<api.Material | null>(null);
  const uploaded = useRef<string | null>(null);
  const requirementsApplied = useRef(false);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  const template = params.get('template');
  const run = async (blank = false) => {
    if (busy) return;
    setStarted(true); setBusy(true); setError('');
    try {
      // The button stays available while the default checkbox value is loading.
      const referenceProfile = showProfileChoice && !blank && (profileChoice ?? (profile.isPending ? !!(await profile.refetch()).data?.latest : !!profile.data?.latest));
      let made = draft.current;
      const post = <T,>(path: string, body: unknown) => request<T>(`/materials/${path}`, { method: 'POST', expectedUser: owner, body: JSON.stringify(body) });
      if (!made) {
        if (kind === 'resume') {
          if (!blank && referenceProfile && basedOnResume && currentResume.data) {
            const extracted = await post<components['schemas']['ExtractRead']>('resume/extract', { file_id: currentResume.data.id, request_id: take('extract') });
            made = await post<api.Material>('resume', { request_id: take(blank ? 'blank-draft' : 'draft'), template: isTemplate(template) ? template : 'classic', content: extracted.content, source_file_id: currentResume.data.id });
          } else if (blank || !referenceProfile) made = await post<api.Material>('resume', { request_id: take(blank ? 'blank-draft' : 'draft'), template: isTemplate(template) ? template : 'classic' });
          else made = await post<api.Material>('resume/from-profile', { request_id: take(blank ? 'blank-draft' : 'draft'), template: isTemplate(template) ? template : 'classic' });
        } else if (kind === 'presentation') {
          made = blank || !referenceProfile ? await ppt.create({ title: purpose, request_id: take(blank ? 'blank-draft' : 'draft'), template: ppt.isTemplate(template) ? template : 'ppt-classic', application_id: application, item_id: item }, owner) : await ppt.generate({ request_id: take(blank ? 'blank-draft' : 'draft'), title: purpose, template: ppt.isTemplate(template) ? template : 'ppt-classic', purpose, duration, requirements, application_id: application, item_id: item }, owner);
        } else if (kind === 'application_form') {
          if (!uploaded.current) uploaded.current = selectedForm || (await forms.upload(file!, take('upload'), owner)).id;
          made = await forms.analyze({ requirements: requirements.slice(0, 2000), request_id: take(blank ? 'blank-draft' : 'draft'), file_id: uploaded.current, application_id: application, item_id: item }, owner);
        } else if (kind === 'submission_package') {
          const plan = await post<hub.Plan>('submission/plans', { request_id: take('plan'), requirements, application_id: application });
          made = await post<api.Material>('submission/documents', { request_id: take(blank ? 'blank-draft' : 'draft'), plan_id: plan.id });
        } else {
          const latestProfile = referenceProfile && !blank ? await getIntake(undefined, owner) : null;
          const selected = choices.find(c => c[0] === kind)?.[1] || '申请材料';
          made = await hub.smart({ request_id: take(blank ? 'blank-draft' : 'draft'), profile_revision: latestProfile?.latest?.profile_revision, use_profile: referenceProfile && !blank, blank, language: 'zh', kind: kind === 'smart' ? 'custom' : kind as hub.SmartInput['kind'], prompt: `${kind === 'custom' ? custom : selected}。${requirements}`.slice(0, 2000), application_id: application, item_id: item }, owner);
        }
        draft.current = made;
      }
      if (!blank && referenceProfile && kind === 'resume' && requirements.trim() && made.content && !requirementsApplied.current) {
        const result = await post<components['schemas']['AssistRead']>('resume/revise', { request_id: take('requirements'), document_id: made.id, content: made.content, instruction: requirements.slice(0, 1000) });
        made = await request<api.Material>(`/materials/resume/${made.id}`, { method: 'PUT', expectedUser: owner, body: JSON.stringify({ expected_revision: made.revision, title: made.title, template: made.template, content: normalize(result.content), reviewed: false }) });
        draft.current = made; requirementsApplied.current = true;
      }
      if (made.form && !made.form.output_file_id) {
        const profile = await getIntake(undefined, owner);
        made = await forms.save(made.id, { request_id: take('form-output'), expected_revision: made.revision, expected_profile_revision: profile.latest?.profile_revision || 0, title: made.title, photo_file_id: made.form.photo_file_id, ai_field_ids: made.form.fields.filter(f => f.source === 'ai').map(f => f.id), values: made.form.fields.map(f => ({ id: f.id, value: f.value || '' })) }, owner);
        draft.current = made;
      }
      if (application) await hub.link({ request_id: take('link'), application_id: application, item_id: item, document_id: made.id, revision: made.revision }, owner);
      if (alive.current) onOpened(made);
    } catch (value) {
      if (alive.current) setError(forms.formError(value));
      // Keep IDs after uncertain transport failures; terminal failures can be retried explicitly.
      if (value instanceof ApiError && !['REQUEST_FAILED', 'INTERNAL_ERROR', 'SUBMISSION_IN_PROGRESS', 'GENERATION_IN_PROGRESS', 'PPT_AI_IN_PROGRESS', 'MODEL_REQUEST_RUNNING'].includes(value.code)) {
        for (const key of ['draft', 'blank-draft', 'plan', 'requirements', 'form-output', 'link']) requestIds.current.delete(key);
      }
    } finally { if (alive.current) setBusy(false); }
  };
  if (started) return <div className="materials-page material-workspace">
    <Link className="back-link" to="/materials" onClick={e => { e.preventDefault(); if (!busy) { setStarted(false); draft.current = null; requestIds.current.clear(); } }}>← 材料制作</Link>
    <div className="page-head"><h1>{choices.find(c => c[0] === kind)?.[1] || '材料制作'}<span className="sub">对话或手动修改，预览并导出材料。</span></h1></div>
    {error && <p role="alert" className="material-error">{error}</p>}
    <div className="material-work-grid"><section className="material-edit-side" aria-label="材料修改"><div className="segmented"><button aria-pressed="true" disabled>对话</button><button disabled>手动修改</button></div>{busy ? <p role="status">正在生成首稿…</p> : <div className="form-actions"><button type="button" className="button button--primary" onClick={() => void run()}>重试</button>{showProfileChoice && <button type="button" className="button button--secondary" onClick={() => { draft.current = null; void run(true); }}>空白开始</button>}</div>}</section><section className="material-preview-side" aria-label="成品预览"><div className="material-preview-content"><div className={kind === 'presentation' ? 'material-slide-paper' : 'material-a4-paper'}>{busy ? '正在生成预览…' : '等待首稿'}</div></div></section></div>
  </div>;
  return <div className="materials-page materials-hub">
    <div className="page-head"><h1>材料制作<span className="sub">简历、PPT、申请表和各类其他材料，都能在这里完成。</span></h1></div>
    <section className="material-template-strip" aria-label="模板条">
      <div className="material-strip-group"><span className="material-strip-label">简历</span><TemplateCards link={() => templateLibrary} /></div>
      <div className="material-strip-group material-strip-ppt"><span className="material-strip-label">PPT</span><Templates value="ppt-classic" onChoose={() => navigate(templateLibrary + (templateParams.size ? '&' : '?') + 'tab=ppt')} /></div>
      <Link className="text-link" to={templateLibrary}>全部模板</Link>
    </section>
    <section className="page-section material-start-section"><div className="page-section-head"><h2>开始制作</h2>{((kind === 'resume' && isTemplate(template)) || (kind === 'presentation' && ppt.isTemplate(template))) && <span>{ppt.isTemplate(template) ? ppt.names[template] : template === 'modern' ? '现代简历' : '经典简历'} · 已选模板</span>}</div>
      <form className="material-start-form" onSubmit={e => { e.preventDefault(); void run(); }}>
        <fieldset disabled={busy || (!!application && project.isPending)}>
          <legend>1. 要制作什么材料？</legend>
          <div className="material-kind-options">{choices.map(([value, label]) => <button className="button button--secondary" aria-pressed={kind === value} type="button" key={value} onClick={() => setChosen(value)}>{label}</button>)}</div>
          {kind === 'custom' && <label>材料名称<input required maxLength={200} value={custom} onChange={e => setCustom(e.target.value)} /></label>}
          <div className="material-requirement-head"><label htmlFor="material-requirements">2. 有什么要求？</label>{showProfileChoice && <div className="material-profile-choice"><label className="material-inline-choice"><input type="checkbox" checked={useProfile} onChange={e => setProfileChoice(e.target.checked)} />参考我的个人画像</label>{profile.isSuccess && !profile.data?.latest && <Link className="text-link" to="/profile">去完善</Link>}</div>}</div><textarea id="material-requirements" aria-label="有什么要求？" rows={2} maxLength={kind === 'submission_package' ? 12000 : 2000} placeholder={kind === 'submission_package' ? '粘贴学校通知' : '填写用途、篇幅或学校要求'} value={requirements} onChange={e => setRequirement(e.target.value)} />
          {kind === 'resume' && useProfile && currentResume.data && <label className="material-inline-choice"><input type="checkbox" checked={basedOnResume} onChange={e => setBasedOnResume(e.target.checked)} />基于当前简历</label>}
          {kind === 'presentation' && <div className="material-ppt-purpose"><label>用途<select aria-label="用途" value={purpose} onChange={e => setPurpose(e.target.value as typeof purpose)}>{['面试自我介绍', '科研汇报', '其他'].map(v => <option key={v}>{v}</option>)}</select></label><label>时长<select aria-label="时长" value={duration} onChange={e => setDuration(Number(e.target.value) as typeof duration)}>{[3, 5, 8].map(v => <option value={v} key={v}>{v} 分钟</option>)}</select></label></div>}
          {kind === 'application_form' && <div className="material-form-source"><label>上传学校表格（Word 或可填写的 PDF）<input type="file" accept=".doc,.docx,.pdf" onChange={e => { setFile(e.target.files?.[0] || null); uploaded.current = null; setSelectedForm(''); }} /></label><label>从文件库选择报名表<select aria-label="从文件库选择报名表" value={selectedForm} onChange={e => { setSelectedForm(e.target.value); setFile(null); uploaded.current = null; }}><option value="">请选择</option>{formTemplates.data?.map(f => <option value={f.id} key={f.id}>{f.filename}</option>)}</select></label></div>}
          {project.isError && <p role="alert">申请读取失败。<button type="button" className="text-button" onClick={() => void project.refetch()}>重试</button></p>}
          <div><button type="submit" className="button button--primary" disabled={!!application && (project.isError || project.isPending) || kind === 'application_form' && !file && !selectedForm || kind === 'custom' && !custom.trim()}>3. 开始制作</button></div>
        </fieldset>
      </form>
    </section>
  </div>;
}
