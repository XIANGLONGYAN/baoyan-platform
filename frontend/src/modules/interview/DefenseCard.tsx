import { useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { materials, versions } from '../materials/api';
import * as api from './api';

export default function DefenseCard({ onSaved }: { onSaved: (item: api.BankQuestion) => void }) {
  const [title, setTitle] = useState('');
  const [material, setMaterial] = useState('');
  const [revision, setRevision] = useState(0);
  const [fields, setFields] = useState({ problem: '', contribution: '', method: '', evidence: '', boundary: '' });
  const [confirmed, setConfirmed] = useState(false);
  const documents = useQuery({ queryKey: ['materials'], queryFn: materials });
  const history = useQuery({ queryKey: ['interview-material-versions', material], queryFn: () => versions(material), enabled: !!material });
  const pending = useRef<{ fingerprint: string; id: string } | null>(null);
  const labels = { problem: '研究／项目问题', contribution: '本人具体任务与团队分工', method: '方法、选择理由与替代方案', evidence: '结果依据与当前成果状态', boundary: '局限、未完成项与待核实问题' };
  const save = useMutation({ mutationFn: () => {
    const document = history.data?.find(item => item.revision === revision);
    const body = { archived: false, school: '', source_url: '', year: null, prompt: `请介绍「${title.trim()}」，说明你本人承担的任务、方法选择与结果局限。`, track: 'research' as const, category: '经历答辩', tags: ['本人贡献', '方法与边界'], source_kind: 'personal' as const,
      source_title: document ? `${document.title} v${document.revision}`.slice(0, 160) : '本人确认的经历准备',
      source_quote: '准备卡由本人填写并核对，不表示系统独立核实。',
      answer_notes: Object.entries(labels).map(([key, label]) => `${label}\n${fields[key as keyof typeof fields] || '待补充'}`).join('\n\n') };
    const fingerprint = JSON.stringify(body);
    if (pending.current?.fingerprint !== fingerprint) pending.current = { fingerprint, id: crypto.randomUUID() };
    return api.createQuestion({ ...body, request_id: pending.current.id });
  }, retry: false, onSuccess: onSaved });
  return <div className="defense-card"><form className="bank-form" onSubmit={e => { e.preventDefault(); save.mutate(); }}><fieldset disabled={save.isPending}>
    <label>经历名称<input required maxLength={160} value={title} onChange={e => { setTitle(e.target.value); setConfirmed(false); }} /></label>
    <div className="bank-fields"><label>参考材料（可选）<select value={material} onChange={e => { setMaterial(e.target.value); setRevision(0); setConfirmed(false); }}><option value="">不关联材料</option>{documents.data?.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
    {material && <label>材料版本<select required value={revision || ''} onChange={e => { setRevision(Number(e.target.value)); setConfirmed(false); }}><option value="">请选择版本</option>{history.data?.map(item => <option key={item.revision} value={item.revision}>v{item.revision}</option>)}</select>{history.isPending && <span role="status">正在读取版本…</span>}{history.isError && <span role="alert">版本读取失败。<button type="button" className="text-link" onClick={() => history.refetch()}>重试</button></span>}</label>}</div>
    {documents.isError && <p role="alert">材料列表读取失败，可先手动整理。<button type="button" className="text-link" onClick={() => documents.refetch()}>重试</button></p>}
    {(Object.entries(labels) as [keyof typeof fields, string][]).map(([key, label]) => <label className={`defense-field defense-${key}`} key={key}>{label}<textarea maxLength={1800} rows={3} value={fields[key]} required={key === 'contribution'} onChange={e => { setFields(old => ({ ...old, [key]: e.target.value })); setConfirmed(false); }} /></label>)}
    <label className="bank-check"><input type="checkbox" required checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />我已核对本人角色、数据依据与已完成／未完成状态</label><div className="bank-submit"><button type="submit" className="button button--primary" disabled={!confirmed || !title.trim() || (!!material && (!revision || !history.data))}>{save.isPending ? '正在保存…' : '保存为答辩题'}</button></div></fieldset></form>{save.isError && <p role="alert" className="interview-error">{api.bankMessage(save.error)}</p>}</div>;
}
