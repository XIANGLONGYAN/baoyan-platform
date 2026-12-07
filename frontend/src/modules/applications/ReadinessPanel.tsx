import { Card } from '../../shared/Card';
import { CheckCircle, Circle } from 'lucide-react';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import * as api from './api';

export function downloadText(filename: string, text: string, type = 'text/plain') {
  const url = URL.createObjectURL(new Blob([text], { type: `${type};charset=utf-8` }));
  const anchor = document.createElement('a');
  anchor.href = url; anchor.download = filename; anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function ReadinessPanel({ record }: { record: api.Project }) {
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get('revision') || record.revision);
  const [input, setInput] = useState(String(selected));
  const valid = Number.isSafeInteger(selected) && selected >= 1 && selected <= record.revision;
  const report = useQuery({ queryKey: ['application-readiness', record.id, selected],
    queryFn: () => api.readiness(record.id, selected), enabled: valid, retry: false });
  const data = report.data;
  const select = () => {
    const next = new URLSearchParams(params); next.set('revision', input); setParams(next);
  };
  return <section className="application-readiness">
    <h2>提交前检查</h2>
    <form className="application-inline" onSubmit={e => { e.preventDefault(); select(); }}>
      <label>项目版本（最新为v{record.revision}）<input name="check-revision" type="number" min={1} max={record.revision} step={1} required value={input} onChange={e => setInput(e.target.value)} /></label>
      <button type="submit" className="button button--secondary">查看这版</button>
    </form>
    {!valid ? <p role="alert">请选择1至{record.revision}之间的项目版本。</p> : report.isPending ? <p role="status">正在核对固定版本…</p> : report.isError ? <div role="alert"><p>{api.message(report.error)}</p><button className="text-link" onClick={() => void report.refetch()}>重新检查</button></div> : data && <>
      <div className="application-section-heading"><p><strong>{data.project.data.school} · v{data.project.revision}</strong><br /><span className="application-muted">检查于{api.date(data.checked_at)}</span></p>
        <div className="application-inline"><button type="button" className="button button--secondary" onClick={() => downloadText(`application-${record.id}-v${data.project.revision}.md`, data.markdown, 'text/markdown')}>下载这份清单</button><button type="button" className="text-link" onClick={() => downloadText(`application-${record.id}-v${data.project.revision}.json`, JSON.stringify(data, null, 2), 'application/json')}>导出检查JSON</button></div>
      </div>
      <ul className="application-check-notes">{data.notes.map(note => <li key={note}>{note}</li>)}</ul>
      <div className="application-readiness-grid"><Card><h3>材料与固定版本</h3>
      {!data.items.length ? <p>这版尚未列出材料。</p> : <ul className="application-check-items">{data.items.map(item => <li key={item.item_id}>
        <strong className="application-check-title">{item.done ? <CheckCircle size={18} aria-hidden="true" /> : <Circle size={18} aria-hidden="true" />}{item.title}</strong><span>{item.done ? '本人已标记准备完成' : '本人尚未标记完成'}</span>
        <p>{item.material_title || '未关联材料标题'}{item.material_revision ? ` · v${item.material_revision}` : ''}</p>
        {item.notes.length ? <ul>{item.notes.map(note => <li key={note}>{note}</li>)}</ul> : null}
      </li>)}</ul>}
      </Card><Card><h3>时间待核对</h3><ul className="application-check-items">{data.times.map(item => <li key={item.kind}><strong>{item.label} · {api.date(item.at)}</strong><p>{item.note}</p></li>)}</ul>
      </Card></div><Link className="text-link" to={`?project=${record.id}`}>返回项目编辑</Link>
    </>}
  </section>;
}
