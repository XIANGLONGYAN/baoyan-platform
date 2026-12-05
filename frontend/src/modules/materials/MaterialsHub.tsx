import { Loading } from '../../shared/Loading';
import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { useAuth } from '../accounts/AuthProvider';
import * as applications from '../applications/api';
import { ApiError, request } from '../../shared/http';
import { getIntake } from '../profile-intake/api';
import * as api from './api';
import * as hub from './hubApi';
import { kindForItem, serviceForItem } from './library';
import { TemplateImage, useTemplateLibrary } from './templateLibrary';
import { isTemplate, normalize } from './resume/model';
import * as ppt from './ppt/api';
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
export const choices = [['resume', '简历'], ['presentation', 'PPT'], ['submission_package', '提交文件包'], ['custom', '其他']] as const;

export function MaterialsHub({ onOpened, folderId, onBusy }: { onOpened: (record: api.Material) => void; folderId?: string; onBusy: (busy: boolean) => void }) {
  const { user } = useAuth();
  const owner = user!.id;
  const library = useTemplateLibrary();
  const [params] = useSearchParams();
  const application = params.get('application');
  const item = params.get('item');
  const project = useQuery({ queryKey: ['material-application', owner, application], queryFn: () => request<applications.Project>(`/applications/projects/${application}`, { expectedUser: owner }), enabled: !!application });
  const currentResume = useQuery({ queryKey: ['materials', owner, 'current-resume'], queryFn: () => request<api.SourceFile | null>('/materials/current-resume', { expectedUser: owner }) });
  const itemTitle = project.data?.data.checklist?.find(i => i.id === item)?.title || '';
  const service = serviceForItem(itemTitle);
  const inferred = kindForItem(itemTitle) || (service === 'smart' ? 'custom' : service);
  const initialKind = ppt.isTemplate(params.get('template')) ? 'presentation' : isTemplate(params.get('template')) ? 'resume' : params.get('kind');
  const inferredKind = choices.some(([key]) => key === inferred) ? inferred : 'custom';
  const [chosen, setChosen] = useState<string | null>(choices.some(([key]) => key === initialKind) ? initialKind : null);
  const kind = chosen || (application ? inferredKind : 'resume');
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

  const [purpose, setPurpose] = useState<NonNullable<ppt.Generate['purpose']>>('面试自我介绍');
  const [duration, setDuration] = useState<3 | 5 | 8>(5);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const requestIds = useRef(new Map<string, string>());
  const take = (key: string) => { if (!requestIds.current.has(key)) requestIds.current.set(key, crypto.randomUUID()); return requestIds.current.get(key)!; };
  const draft = useRef<api.Material | null>(null);
  const requirementsApplied = useRef(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const [templateChoice, setTemplateChoice] = useState<string | null>(params.get('template'));
  const templateKind = kind === 'resume' ? 'resume_docx' : kind === 'presentation' ? 'ppt' : null;
  const templates = (library.data || []).filter(t => t.kind === templateKind);
  const defaultTemplate = kind === 'presentation' ? 'ppt-academic-blue' : 'resume-cn-classic';
  const template = (templateChoice && (kind === 'resume' ? isTemplate(templateChoice) : kind === 'presentation' && ppt.isTemplate(templateChoice)) ? templateChoice : null) || (templates.some(t => t.id === defaultTemplate) ? defaultTemplate : templates[0]?.id) || (kind === 'presentation' ? 'ppt-classic' : 'classic');
  const selectedTemplate = templates.find(t => t.id === template);
  const unavailableTemplate = !!templateChoice && !(kind === 'resume' ? isTemplate(templateChoice) : kind === 'presentation' && ppt.isTemplate(templateChoice));
  const picker = useRef<HTMLDivElement>(null);
  const attachment = useRef<api.SourceFile | null>(null);
  const fingerprint = useRef('');
  const running = useRef(false);
  const run = async (blank = false) => {
    if (running.current) return;
    const key = JSON.stringify([blank, kind, template, requirements, custom, file && [file.name, file.size, file.lastModified], profileChoice, basedOnResume, purpose, duration, folderId]);
    if (fingerprint.current !== key) { draft.current = null; requestIds.current.clear(); requirementsApplied.current = false; attachment.current = null; fingerprint.current = key; }
    running.current = true; setBusy(true); onBusy(true); setError('');
    try {
      // The button stays available while the default checkbox value is loading.
      const referenceProfile = showProfileChoice && !blank && (profileChoice ?? (profile.isPending ? !!(await profile.refetch()).data?.latest : !!profile.data?.latest));
      if (!blank && file && ['custom', 'presentation'].includes(kind) && !referenceProfile) throw new Error('attachment-profile');
      let made = draft.current;
      if (file && !blank && !attachment.current) {
        const body = new FormData(); body.append('file', file); body.append('request_id', take('attachment'));
        if (folderId) body.append('folder_id', folderId);
        attachment.current = await request<api.SourceFile>('/materials/files', { method: 'POST', body, expectedUser: owner });
      }
      const source = attachment.current || (basedOnResume ? currentResume.data : null);
      const contextRequirements = [requirements, attachment.current?.text ? `附件 ${attachment.current.filename}：${attachment.current.text}` : ''].filter(Boolean).join('\n');
      if (kind === 'presentation' && attachment.current) {
        if (!attachment.current.text?.trim()) throw new ApiError('FILE_TEXT_UNAVAILABLE', 422);
        if (contextRequirements.length > 2000) throw new Error('attachment-length');
      }
      const post = <T,>(path: string, body: unknown) => request<T>(`/materials/${path}`, { method: 'POST', expectedUser: owner, body: JSON.stringify(body) });
      if (!made) {
        if (kind === 'resume') {
          if (!blank && source) {
            const extracted = await post<components['schemas']['ExtractRead']>('resume/extract', { file_id: source.id, request_id: take('extract') });
            made = await post<api.Material>('resume', { request_id: take(blank ? 'blank-draft' : 'draft'), template: isTemplate(template) ? template : 'classic', content: extracted.content, source_file_id: source.id });
          } else if (blank || !referenceProfile) made = await post<api.Material>('resume', { request_id: take(blank ? 'blank-draft' : 'draft'), template: isTemplate(template) ? template : 'classic' });
          else made = await post<api.Material>('resume/from-profile', { request_id: take(blank ? 'blank-draft' : 'draft'), template: isTemplate(template) ? template : 'classic' });
        } else if (kind === 'presentation') {
          made = blank || !referenceProfile ? await ppt.create({ title: purpose, request_id: take(blank ? 'blank-draft' : 'draft'), template: ppt.isTemplate(template) ? template : 'ppt-classic', application_id: application, item_id: item }, owner) : await ppt.generate({ request_id: take(blank ? 'blank-draft' : 'draft'), title: purpose, template: ppt.isTemplate(template) ? template : 'ppt-classic', purpose, duration, requirements: contextRequirements, application_id: application, item_id: item }, owner);
        } else if (kind === 'submission_package') {
          const plan = await post<hub.Plan>('submission/plans', { request_id: take('plan'), requirements, application_id: application });
          made = await post<api.Material>('submission/documents', { request_id: take('draft'), plan_id: plan.id });
        } else if (attachment.current && !blank) {
          const latestProfile = referenceProfile ? await getIntake(undefined, owner) : null;
          made = await post<api.Material>('generate', { request_id: take('draft'), kind: 'custom', language: 'zh', requirements: `${custom}。${requirements}`.slice(0, 2000), attachment_ids: [attachment.current.id], profile_revision: latestProfile?.latest?.profile_revision, folder_id: folderId });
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
      if (folderId) {
        made = await request<api.Material>(`/materials/documents/${made.id}`, { method: 'PATCH', expectedUser: owner, body: JSON.stringify({ folder_id: folderId, expected_revision: made.revision, title: made.title, body: made.body, reviewed: made.reviewed }) });
        draft.current = made;
      }
      if (application) await hub.link({ request_id: take('link'), application_id: application, item_id: item, document_id: made.id, revision: made.revision }, owner);
      if (alive.current) onOpened(made);
    } catch (value) {
      if (alive.current) setError(value instanceof Error && value.message === 'attachment-profile' ? '使用附件生成这类材料需先完善并勾选个人画像，也可以手动新建。' : value instanceof Error && value.message === 'attachment-length' ? 'PPT 的附件文字与要求合计不能超过 2000 字，请精简附件或要求。' : forms.formError(value));
      // Keep IDs after uncertain transport failures; terminal failures can be retried explicitly.
      if (value instanceof ApiError && !['REQUEST_FAILED', 'INTERNAL_ERROR', 'SUBMISSION_IN_PROGRESS', 'GENERATION_IN_PROGRESS', 'PPT_AI_IN_PROGRESS', 'MODEL_REQUEST_RUNNING'].includes(value.code)) {
        for (const key of ['draft', 'blank-draft', 'plan', 'requirements', 'form-output', 'link']) requestIds.current.delete(key);
      }
    } finally { running.current = false; if (alive.current) { setBusy(false); onBusy(false); } }
  };
  return <div className="materials-hub">
    <section className="page-section material-start-section"><div className="page-section-head"><h2>开始制作</h2></div>
      {templateKind && selectedTemplate && <div className="material-selected-template"><TemplateImage id={selectedTemplate.id} label={selectedTemplate.name + '缩略图'} /><span>已选模板：{selectedTemplate.name}</span><button className="text-button" type="button" disabled={busy} onClick={() => picker.current?.scrollIntoView({ behavior: 'instant', block: 'center' })}>更换</button><button className="text-button" type="button" disabled={busy} onClick={() => setTemplateChoice(null)}>取消</button></div>}
      {unavailableTemplate && <p role="alert">选中的模板暂不可用，请重新选择或<button type="button" className="text-button" onClick={() => setTemplateChoice(null)}>取消模板选择</button>。</p>}
      {error && <p id="material-start-error" role="alert" className="material-error">{error}</p>}
      <Loading active={busy} label="正在生成草稿…" />
      <form className="material-start-form" onSubmit={e => { e.preventDefault(); void run(); }}>
        <fieldset disabled={busy || (!!application && project.isPending)} aria-describedby={error ? "material-start-error" : undefined}>
          <legend>1. 要制作什么材料？</legend>
          <div className="material-kind-options">{choices.map(([value, label]) => <button className="button button--secondary" aria-pressed={kind === value} type="button" key={value} onClick={() => { setChosen(value); setTemplateChoice(null); }}>{label}</button>)}</div>
          {templateKind && <div ref={picker}><div className="material-template-choices" role="group" aria-label="选择模板">{templates.map(t => <button className="material-template-choice" aria-pressed={template === t.id} type="button" key={t.id} onClick={() => setTemplateChoice(t.id)}><TemplateImage id={t.id} label={t.name + '缩略图'} /><span>{t.name}</span></button>)}</div>{library.isError && <p role="alert">模板读取失败。<button className="text-button" type="button" onClick={() => void library.refetch()}>重试</button></p>}</div>}
          {kind === 'custom' && <label>材料名称<input required maxLength={200} value={custom} onChange={e => setCustom(e.target.value)} /></label>}
          <div className="material-requirements-group"><div className="material-requirement-head"><label htmlFor="material-requirements">2. 有什么要求？</label>{showProfileChoice && <div className="material-profile-choice"><label className="material-inline-choice"><input type="checkbox" checked={useProfile} onChange={e => setProfileChoice(e.target.checked)} />参考我的个人画像</label>{profile.isSuccess && !profile.data?.latest && <Link className="text-link" to="/profile">去完善</Link>}</div>}</div><textarea id="material-requirements" aria-label="有什么要求？" rows={2} maxLength={kind === 'submission_package' ? 12000 : 2000} placeholder={kind === 'submission_package' ? '粘贴学校通知' : '填写用途、篇幅或学校要求'} value={requirements} onChange={e => setRequirement(e.target.value)} /></div>
          {kind === 'resume' && useProfile && currentResume.data && <label className="material-inline-choice"><input type="checkbox" checked={basedOnResume} onChange={e => setBasedOnResume(e.target.checked)} />基于当前简历</label>}
          {kind === 'presentation' && <div className="material-ppt-purpose"><label>用途<select aria-label="用途" value={purpose} onChange={e => setPurpose(e.target.value as typeof purpose)}>{['面试自我介绍', '科研汇报', '其他'].map(v => <option key={v}>{v}</option>)}</select></label><label>时长<select aria-label="时长" value={duration} onChange={e => setDuration(Number(e.target.value) as typeof duration)}>{[3, 5, 8].map(v => <option value={v} key={v}>{v} 分钟</option>)}</select></label></div>}
          <label>附件（可选）<input type="file" accept=".pdf,.docx,.pptx,.txt,.md" onChange={e => setFile(e.target.files?.[0] || null)} /></label>
          {file && <p>已选附件：{file.name}。生成时上传并读取，手动新建不使用附件。</p>}
          {project.isError && <p role="alert">申请读取失败。<button type="button" className="text-button" onClick={() => void project.refetch()}>重试</button></p>}
          <div className="form-actions"><button type="submit" className="button button--primary" disabled={unavailableTemplate || !!templateKind && library.isPending || !!application && (project.isError || project.isPending) || kind === 'custom' && !custom.trim()}>生成草稿</button><button type="button" className="button button--secondary" disabled={unavailableTemplate || kind === 'submission_package' || !!templateKind && library.isPending || !!application && (project.isError || project.isPending)} onClick={() => void run(true)}>手动新建</button></div>
          {kind === 'submission_package' && <p className="muted">文件包需先生成文件清单，再手动调整内容与顺序。</p>}
        </fieldset>
      </form>
    </section>
  </div>;
}
