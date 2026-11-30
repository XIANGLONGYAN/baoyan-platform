import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { useAuth } from '../../accounts/AuthProvider';
import { ApiError, request } from '../../../shared/http';
import * as applications from '../../applications/api';
import type { Material } from '../api';
import * as api from './api';
import { Templates } from './Templates';
import { PptEditor } from './PptEditor';
import './ppt.css';

export function PptWorkspace({ record, listHref }: { record?: Material; listHref: string }) {
  return record?.ppt_content ? <PptEditor key={record.id} record={record} listHref={listHref} /> : <NewPpt listHref={listHref} />;
}

function NewPpt({ listHref }: { listHref: string }) {
  const { user } = useAuth();
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [title, setTitle] = useState('');
  const [purpose, setPurpose] = useState<NonNullable<api.Generate['purpose']>>('面试自我介绍');
  const [duration, setDuration] = useState<3 | 5 | 8>(5);
  const [template, setTemplate] = useState<api.TemplateId>(() => api.isTemplate(params.get('template')) ? params.get('template') as api.TemplateId : 'ppt-classic');
  const [application, setApplication] = useState(params.get('application') || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [unlinked, setUnlinked] = useState<Material | null>(null);
  const items = useQuery({ queryKey: ['ppt-applications', user?.id], queryFn: () => applications.projects('active', '', 0) });
  const operation = useRef<{ fingerprint: string; id: string } | null>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, [user?.id]);
  const open = (record: Material) => {
    cache.setQueryData(['materials', user?.id, 'document', record.id], record);
    void cache.invalidateQueries({ queryKey: ['materials', user?.id] });
    const next = new URLSearchParams(); next.set('document', record.id);
    if (application) next.set('application', application);
    setParams(next, { replace: true });
  };
  const make = async (generate: boolean) => {
    if (!user || busy) return;
    const owner = user.id;
    setBusy(true); setError('');
    const item = application && application === params.get('application') ? params.get('item') || null : null;
    const body = { title: title.trim() || purpose, template, application_id: application || null, item_id: item,
      ...(generate ? { purpose, duration } : {}) };
    const fingerprint = JSON.stringify([generate, body]);
    if (operation.current?.fingerprint !== fingerprint) operation.current = { fingerprint, id: crypto.randomUUID() };
    try {
      const payload = { ...body, request_id: operation.current.id };
      const made = generate ? await api.generate({ ...payload, purpose, duration, requirements: '' }, owner) : await api.create(payload, owner);
      if (!alive.current) return;
      if (application && item) {
        try {
          // The second request starts after an await: pin the original account on every write.
          for (let attempt = 0; ; attempt++) {
            const project = await request<applications.Project>(`/applications/projects/${application}`, { expectedUser: owner });
            if (!project.data.checklist?.some(entry => entry.id === item)) throw new ApiError('CHECKLIST_ITEM_NOT_FOUND', 404);
            const data = { ...project.data, checklist: project.data.checklist.map(entry => entry.id === item
              ? { ...entry, done: true, material_id: made.id, material_revision: null } : entry) };
            try {
              await request(`/applications/projects/${application}`, { method: 'PATCH', expectedUser: owner,
                body: JSON.stringify({ request_id: crypto.randomUUID(), expected_revision: project.revision, data }) });
              void cache.invalidateQueries({ queryKey: ['applications'] }); break;
            } catch (value) { if (attempt || !(value instanceof ApiError) || value.status !== 409 || value.code === 'SESSION_CHANGED') throw value; }
          }
        } catch (value) {
          if (alive.current) { setUnlinked(made); setError(`PPT 已保存，关联申请失败。${api.message(value)}`); }
          return;
        }
      }
      if (alive.current) open(made);
    } catch (value) {
      if (alive.current) setError(api.message(value));
      if (value instanceof ApiError && value.code !== 'PPT_AI_IN_PROGRESS') operation.current = null;
    } finally { if (alive.current) setBusy(false); }
  };
  return <div className="materials-page page-narrow ppt-new">
    <Link className="back-link" to={listHref}>← 全部材料</Link>
    <div className="page-head"><h1>新建 PPT<span className="sub">把个人经历整理成演示与讲稿。</span></h1></div>
    {error && <p role="alert">{error}</p>}
    {unlinked ? <button type="button" className="button button--primary" onClick={() => open(unlinked)}>打开已保存的 PPT</button> :
      <form className="ppt-form" onSubmit={event => { event.preventDefault(); void make(true); }}>
        <fieldset disabled={busy}>
          <label>名称<input value={title} maxLength={200} placeholder={purpose} onChange={event => setTitle(event.target.value)} /></label>
          <div className="ppt-fields">
            <label>用途<select aria-label="用途" value={purpose} onChange={event => setPurpose(event.target.value as typeof purpose)}>{['面试自我介绍', '科研汇报', '其他'].map(value => <option key={value}>{value}</option>)}</select></label>
            <label>时长<select aria-label="时长" value={duration} onChange={event => setDuration(Number(event.target.value) as typeof duration)}>{[3, 5, 8].map(value => <option key={value} value={value}>{value} 分钟</option>)}</select></label>
          </div>
          <label>关联申请（可选）<select aria-label="关联申请（可选）" value={application} onChange={event => setApplication(event.target.value)}>
            <option value="">通用</option>
            {application && !items.data?.items.some(item => item.id === application) && <option value={application}>当前申请</option>}
            {items.data?.items.map(item => <option value={item.id} key={item.id}>{[item.data.school, item.data.department, item.data.program].filter(Boolean).join(' ')}</option>)}
          </select></label>
          <div><h2>PPT 模板</h2><Templates value={template} onChoose={setTemplate} disabled={busy} /></div>
          <div className="ppt-actions"><button className="button button--primary" type="submit">{busy ? '处理中…' : '从个人画像生成'}</button>
            <button className="button button--secondary" type="button" onClick={() => void make(false)}>从空白开始</button></div>
        </fieldset>
      </form>}
  </div>;
}
