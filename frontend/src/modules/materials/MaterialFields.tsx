import { useQuery } from '@tanstack/react-query';
import { request } from '../../shared/http';
import type { SourceFile } from './api';
import type { Draft } from './useMaterialSave';
import { ResumeBlocks } from './resume/ResumeBlocks';
import { TemplateCards } from './resume/TemplateCards';
import { isTemplate, normalize } from './resume/model';
import * as ppt from './ppt/api';
import { FormPhoto } from './forms/FormWorkspace';
import { Templates } from './ppt/Templates';

export function MaterialFields({ draft, change, page, setPage, owner }: { draft: Draft; change: (next: Draft) => void; page: number; setPage: (page: number) => void; owner: string }) {
  const photos = useQuery({ queryKey: ['materials', owner, 'files'], queryFn: () => request<SourceFile[]>('/materials/files', { expectedUser: owner }), enabled: !!draft.form?.fields.some(f => f.kind === 'photo') });
  const slide = draft.ppt_content?.slides[page - 1];
  const patchSlide = (patch: Partial<ppt.Slide>) => {
    if (draft.ppt_content && slide) change({ ...draft, ppt_content: { slides: draft.ppt_content.slides.map(s => s.id === slide.id ? { ...s, ...patch } : s) } });
  };
  const reorder = (direction: number) => {
    const slides = [...draft.ppt_content!.slides]; const target = page - 1 + direction;
    [slides[page - 1], slides[target]] = [slides[target], slides[page - 1]];
    change({ ...draft, ppt_content: { slides } }); setPage(page + direction);
  };
  return <div className="material-fields">
    <label>材料标题<input value={draft.title} maxLength={200} onChange={e => change({ ...draft, title: e.target.value })} /></label>
    {draft.content ? <>
      <ResumeBlocks pending={new Set()} title={draft.title} content={normalize(draft.content)} onTitle={title => change({ ...draft, title })} onChange={content => change({ ...draft, content })} />
      <details><summary>模板</summary><TemplateCards value={isTemplate(draft.template) ? draft.template : 'classic'} onChoose={template => change({ ...draft, template })} /></details>
    </> : slide && draft.ppt_content ? <>
      <div className="page-section-head"><h2>幻灯片</h2><button type="button" className="text-button" disabled={draft.ppt_content.slides.length >= 24} onClick={() => { change({ ...draft, ppt_content: { slides: [...draft.ppt_content!.slides, ppt.blankSlide()] } }); setPage(draft.ppt_content!.slides.length + 1); }}>＋ 添加一页</button></div>
      <ol className="ppt-slide-list">{draft.ppt_content.slides.map((s, i) => <li key={s.id}><button type="button" aria-current={page === i + 1 ? 'step' : undefined} onClick={() => setPage(i + 1)}>{i + 1}. {s.title || '未命名'}</button></li>)}</ol>
      <div className="material-actions"><button type="button" className="text-button" disabled={page <= 1} onClick={() => reorder(-1)}>上移</button><button type="button" className="text-button" disabled={page >= draft.ppt_content.slides.length} onClick={() => reorder(1)}>下移</button><button type="button" className="text-button" disabled={draft.ppt_content.slides.length <= 1} onClick={() => { change({ ...draft, ppt_content: { slides: draft.ppt_content!.slides.filter((_, i) => i !== page - 1) } }); setPage(Math.max(1, page - 1)); }}>删除这一页</button></div>
      <label>版式<select aria-label="版式" value={slide.layout || 'bullets'} onChange={e => patchSlide({ layout: e.target.value as ppt.Slide['layout'] })}><option value="cover">封面</option><option value="agenda">目录</option><option value="section">章节</option><option value="bullets">要点</option><option value="two_column">双栏</option><option value="timeline">时间线</option><option value="closing">结束页</option></select></label>
      <label>标题<input value={slide.title} maxLength={100} onChange={e => patchSlide({ title: e.target.value })} /></label>
      {slide.bullets?.map((bullet, i) => <div className="ppt-bullet" key={i}><label>要点 {i + 1}<textarea rows={2} maxLength={240} value={bullet} onChange={e => patchSlide({ bullets: slide.bullets!.map((s, j) => j === i ? e.target.value : s) })} /></label><button className="text-button" type="button" aria-label={`删除要点 ${i + 1}`} onClick={() => patchSlide({ bullets: slide.bullets!.filter((_, j) => j !== i) })}>删除</button></div>)}
      <button className="text-button" type="button" disabled={(slide.bullets?.length || 0) >= 8} onClick={() => patchSlide({ bullets: [...(slide.bullets || []), ''] })}>＋ 添加要点</button>
      <label>讲稿<textarea aria-label="讲稿" rows={5} maxLength={3000} value={slide.notes || ''} onChange={e => patchSlide({ notes: e.target.value })} /></label>
      <details><summary>模板</summary><Templates value={ppt.isTemplate(draft.template) ? draft.template : 'ppt-classic'} onChoose={template => change({ ...draft, template })} /></details>
    </> : draft.form ? <>
      {draft.form.fields.some(f => f.kind === 'photo' && !f.manual) && <label>证件照<select value={draft.form.photo_file_id || ''} onChange={e => change({ ...draft, form: { ...draft.form!, photo_file_id: e.target.value || null } })}><option value="">需要你填</option>{photos.data?.filter(f => f.media_type.startsWith('image/')).map(f => <option value={f.id} key={f.id}>{f.filename}</option>)}</select></label>}
      <div className="form-table-scroll"><table className="form-review"><thead><tr><th>表格项目</th><th>填入内容</th><th>来源</th></tr></thead><tbody>{[...draft.form.fields].sort((a, b) => Number(b.source === 'missing' && !b.manual) - Number(a.source === 'missing' && !a.manual)).map(f => <tr key={f.id} data-source={f.source}><th><label htmlFor={`value-${f.id}`}>{f.label}</label></th><td>{f.manual ? '需手工处理' : f.kind === 'photo' ? <FormPhoto id={draft.form!.photo_file_id} owner={owner} /> : f.options?.length ? <select id={`value-${f.id}`} value={f.value} onChange={e => change({ ...draft, form: { ...draft.form!, fields: draft.form!.fields.map(v => v.id === f.id ? { ...v, value: e.target.value } : v) } })}><option value="">请选择</option>{f.options.map(v => <option key={v}>{v}</option>)}</select> : <textarea id={`value-${f.id}`} aria-label={f.label} rows={f.kind === 'long' ? 4 : 1} value={f.value} maxLength={f.limit_unit === 'words' ? 6000 : f.max_length} onChange={e => change({ ...draft, form: { ...draft.form!, fields: draft.form!.fields.map(v => v.id === f.id ? { ...v, value: e.target.value } : v) } })} />}</td><td>{f.manual ? '需手工处理' : { profile: '个人画像', ai: 'AI 撰写', missing: '需要你填' }[f.source]}</td></tr>)}</tbody></table></div>
    </> : draft.plan ? <>
      <label>导出格式<select value={draft.plan.format} onChange={e => change({ ...draft, plan: { ...draft.plan!, format: e.target.value as 'pdf' | 'zip' } })}><option value="zip">ZIP</option><option value="pdf">合并 PDF</option></select></label>
      <ol className="row-list">{draft.plan.entries.map((entry, i) => <li key={i}><label>文件 {i + 1}<input value={entry.name} maxLength={200} onChange={e => change({ ...draft, plan: { ...draft.plan!, entries: draft.plan!.entries.map((v, j) => j === i ? { ...v, name: e.target.value } : v) } })} /></label><div className="material-actions"><button className="text-button" type="button" disabled={!i} onClick={() => { const entries = [...draft.plan!.entries]; [entries[i - 1], entries[i]] = [entries[i], entries[i - 1]]; change({ ...draft, plan: { ...draft.plan!, entries } }); }}>上移</button><button type="button" className="text-button" onClick={() => change({ ...draft, plan: { ...draft.plan!, entries: draft.plan!.entries.filter((_, j) => i !== j) } })}>移除</button></div></li>)}</ol>
    </> : <label>正文<textarea aria-label="正文" rows={22} maxLength={40000} value={draft.body} onChange={e => change({ ...draft, body: e.target.value })} /></label>}
  </div>;
}
