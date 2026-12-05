import { ApiError } from '../../shared/http';
import { useEffect, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import * as api from './api';

const fields = [['name', '姓名'], ['school', '学校或机构'], ['department', '院系'], ['title', '职称'], ['email', '邮箱'], ['phone', '电话或其他联系方式'], ['homepage', '主页'], ['research', '研究方向'], ['match_explanation', '与我的匹配度'], ['contact_status', '联系进展']] as const;

export default function PersonalInfoEditor({ item, saved }: { item: api.Intent; saved: (item: api.Intent) => void }) {
  const [base, setBase] = useState(item.revision);
  const [info, setInfo] = useState(() => ({ contact_status: '', email: '', phone: '', title: '', ...item.preferences.personal_info,
    name: item.preferences.personal_info?.name || item.target.name,
    school: item.preferences.personal_info?.school || item.target.school,
    department: item.preferences.personal_info?.department || item.target.department,
    homepage: item.preferences.personal_info?.homepage || item.homepage,
    research: item.preferences.personal_info?.research || '',
    match_explanation: item.preferences.personal_info?.match_explanation || (item.origin === 'discovery' ? item.target.fit_reason : '') }));
  const [custom, setCustom] = useState(() => Object.entries(item.preferences.personal_info?.custom_fields || {}).map(([name, value]) => ({ name, value })));
  const [notice, setNotice] = useState('');
  const [role, setRole] = useState<'' | '大导' | '小导'>(item.preferences.personal_info?.mentor_role || '');
  const [seniors, setSeniors] = useState((item.preferences.personal_info?.related_senior_names || []).join('，'));
  const [juniors, setJuniors] = useState((item.preferences.personal_info?.related_junior_names || []).join('，'));
  const savedHomepage = item.preferences.personal_info?.homepage || item.homepage;
  const homepageChanged = info.homepage.trim() !== savedHomepage;
  const management = JSON.stringify([item.preferences.note, item.preferences.tags, item.preferences.priority, item.preferences.position, item.preferences.archived]);
  useEffect(() => { setBase(item.revision); }, [management]);
  const update = useMutation({ mutationFn: () => {
    const names = custom.map(f => f.name.trim());
    if (names.some(n => !n) || new Set(names).size !== names.length) throw new Error('自定义信息名称不能为空或重复。');
    return api.edit(item.id, { request_id: crypto.randomUUID(), expected_revision: base,
      preferences: { ...item.preferences, personal_info: { ...info, mentor_role: role,
        related_senior_names: seniors.split(/[,，、\n]/).map(n => n.trim()).filter(Boolean),
        related_junior_names: juniors.split(/[,，、\n]/).map(n => n.trim()).filter(Boolean),
        custom_fields: Object.fromEntries(custom.map(f => [f.name.trim(), f.value])) } } });
  }, retry: false, onSuccess: result => { setBase(result.revision); saved(result); setNotice('导师信息已保存'); } });
  const fill = useMutation({ mutationFn: () => api.homepageDraft(item.id, { expected_revision: base, homepage: info.homepage.trim(),
    custom_fields: custom.filter(f => f.name.trim() && !f.value.trim()).map(f => f.name.trim()) }), retry: false,
    onSuccess: result => {
      setInfo(current => {
        const next = { ...current };
        for (const key of ['name', 'school', 'department', 'title', 'email', 'phone', 'research'] as const) {
          if (!next[key]?.trim() && result.info[key]?.trim()) next[key] = result.info[key];
        }
        return next;
      });
      setCustom(current => current.map(field => !field.value.trim() && result.info.custom_fields?.[field.name.trim()]
        ? { ...field, value: result.info.custom_fields[field.name.trim()] } : field));
      setNotice('官网读取完成，已补充可用的空白栏目。请保存导师信息。');
    } });
  const invalid = update.error instanceof ApiError && update.error.status === 422;
  const errorId = `intent-info-error-${item.id}`;
  return <form className="intent-form" onSubmit={e => { e.preventDefault(); if (!fill.isPending) update.mutate(); }}>
    <h3>维护导师信息</h3><p className="intent-muted">这里的修改仅保存在你的收藏中。可以维护联系方式、研究方向、招生情况、论文和其他信息。</p>
    <div className="intent-actions"><button type="button" className="button button--secondary" disabled={fill.isPending || update.isPending || !info.homepage.trim()} onClick={() => { setNotice(''); fill.mutate(); }}>{fill.isPending ? '正在读取官网…' : '从官网补全信息'}</button><span className="intent-muted">读取个人主页，补充空白栏目，再点击保存。</span></div>
    {fill.isError && <p role="alert">{api.message(fill.error)}</p>}
    <div className="intent-form-grid">{fields.map(([key, label]) => <label key={key}>{label}{key === 'research' || key === 'match_explanation'
      ? <textarea aria-label={label} aria-invalid={invalid || undefined} aria-describedby={update.isError ? errorId : undefined} rows={4} maxLength={10000} value={info[key] || ''} onChange={e => setInfo({ ...info, [key]: e.target.value })} />
      : <input disabled={fill.isPending && (key === 'homepage' || key === 'name' || key === 'school')} aria-label={label} aria-invalid={invalid || undefined} aria-describedby={update.isError ? errorId : undefined} type={key === 'homepage' ? 'url' : 'text'} placeholder={key === 'homepage' ? 'https://…' : undefined} maxLength={key === 'homepage' ? 2000 : key === 'name' ? 150 : key === 'title' ? 200 : 500} value={info[key] || ''} onChange={e => { setInfo({ ...info, [key]: e.target.value }); setNotice(''); }} />}{key === 'homepage' && <><span className="intent-muted" role="status">{homepageChanged ? '主页修改尚未保存，保存后上方按钮才会更新。' : savedHomepage ? '主页已保存，可点击姓名旁的官方主页。' : '填写完整链接后，点击下方按钮保存。'}</span><button className="button button--secondary" type="submit" disabled={fill.isPending || update.isPending || !homepageChanged}>{update.isPending ? '正在保存…' : info.homepage.trim() ? '保存并启用主页' : '保存主页修改'}</button></>}</label>)}</div>
    <div className="intent-form-grid"><label>大导/小导<select value={role} onChange={e => setRole(e.target.value as typeof role)}><option value="">未标注</option><option value="大导">大导</option><option value="小导">小导</option></select></label>
      <label>相关大导姓名<textarea aria-label="相关大导姓名" rows={2} value={seniors} maxLength={3029} onChange={e => setSeniors(e.target.value)} placeholder="多个姓名用逗号或换行分隔" /></label>
      <label>相关小导姓名<textarea aria-label="相关小导姓名" rows={2} value={juniors} maxLength={3029} onChange={e => setJuniors(e.target.value)} placeholder="多个姓名用逗号或换行分隔" /></label></div>
    <h4>自定义信息</h4>{custom.map((field, index) => <div className="intent-form-grid" key={index}>
      <label>信息名称<input required maxLength={100} value={field.name} onChange={e => setCustom(custom.map((f, i) => i === index ? { ...f, name: e.target.value } : f))} /></label>
      <label>信息内容<textarea aria-label="信息内容" rows={3} maxLength={4000} value={field.value} onChange={e => setCustom(custom.map((f, i) => i === index ? { ...f, value: e.target.value } : f))} /></label>
      <button type="button" className="text-link" onClick={() => setCustom(custom.filter((_, i) => i !== index))}>移除这项信息</button></div>)}
    <div className="intent-actions"><button type="button" className="button button--secondary" disabled={custom.length >= 30} onClick={() => setCustom([...custom, { name: '', value: '' }])}>添加信息项</button>
      <button type="submit" className="button button--primary" disabled={fill.isPending || update.isPending}>保存导师信息</button></div>
    {notice && <p role="status">{notice}</p>}{update.isError && <p id={errorId} role="alert">{update.error instanceof Error && update.error.message.startsWith('自定义') ? update.error.message : api.message(update.error)}</p>}
    {item.revision !== base && <p role="status">记录已更新。请先保留未保存文字，再重新打开该导师后编辑。</p>}
  </form>;
}
