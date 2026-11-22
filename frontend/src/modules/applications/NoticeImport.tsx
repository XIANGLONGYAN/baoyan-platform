import { useState } from 'react';
import type { Data } from './api';
import { extractFields, isTime, labels, type Candidate, type Field } from './noticeFields';

export default function NoticeImport({data, apply, inline = false}: {inline?:boolean; data:Data; apply:(patch:Partial<Data>)=>void}) {
  const [text,setText] = useState('');
  const [rows,setRows] = useState<Candidate[] | null>(null);
  const [choices,setChoices] = useState<Partial<Record<Field,number>>>({});
  const [status,setStatus] = useState('');
  function extract() {
    const candidates = extractFields(text);
    setRows(candidates);
    const selected: Partial<Record<Field,number>> = {};
    candidates.forEach((c,i) => {
      if (!data[c.field] && candidates.filter(x => x.field === c.field).length === 1 && (!isTime(c.field) || c.value.includes('T'))) selected[c.field] = i;
    });
    setChoices(selected); setStatus('');
  }
  const contents = <>
    <label>通知或邮件正文<textarea rows={5} maxLength={80000} value={text} placeholder="粘贴院校通知或邮件正文，保留日期和时间。" onChange={e=>{setText(e.target.value);setRows(null);setStatus('');}}/></label>
    <button type="button" className="button button--secondary" disabled={!text.trim()} onClick={extract}>提取关键信息</button>
    {rows && <div><p>{rows.length ? '对照原句勾选要填入的字段。只有日期的节点请补全北京时间。' : '未识别到明确的字段。可粘贴含学校、完整日期及时间的原句，或手动填写。'}</p>
      {rows.map((row,i) => <div className="import-row" key={i}><label className="application-check">
        <input type="checkbox" checked={choices[row.field]===i} onChange={e=>setChoices({...choices,[row.field]:e.target.checked?i:undefined})}/>
        {labels[row.field]}{data[row.field] ? '（将替换已有值）' : ''}</label>
        {isTime(row.field) ? <><small>{row.value.includes('T') ? '' : '原文日期 '+row.value+'，请核对具体时刻'}</small><input type="datetime-local" aria-label={'核对'+labels[row.field]} value={row.value.includes('T')?row.value:''} onChange={e=>setRows(rows.map((r,j)=>i===j?{...r,value:e.target.value}:r))}/></> : <strong>{row.value}</strong>}
        <small>原文 · {row.evidence}</small></div>)}
      {!!rows.length && <button type="button" className="button button--primary" disabled={!rows.some((r,i)=>choices[r.field]===i) || rows.some((r,i)=>choices[r.field]===i && isTime(r.field) && !r.value.includes('T'))} onClick={()=>{
        const patch = Object.fromEntries(rows.filter((r,i)=>choices[r.field]===i).map(r=>[r.field,isTime(r.field)?r.value+'+08:00':r.value]));
        apply(patch); setRows(null);setText('');setStatus('已填入申请草稿，请核对后保存项目。');
      }}>填入已选字段</button>}</div>}
    {status && <p role="status">{status}</p>}
  </>;
  return inline ? <div className="application-import">{contents}</div> : <details className="application-import"><summary>从通知或邮件自动填写</summary>{contents}</details>;
}
