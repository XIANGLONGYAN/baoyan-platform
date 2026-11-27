import { useState } from 'react';
import { Text, Choice, Checks } from './controls';
import { EditForm, type Editing } from './sections';
import { categories, type Basic, type FileRecord, type ResumeRecord } from './portfolio';
import { obj, options, str } from './model';

export function BasicDetailsEditor({ basic, ctx, onSave }: { basic: Basic; ctx: Editing; onSave: (value: Basic) => void }) {
  const [draft, setDraft] = useState(() => structuredClone(basic));
  const set = <K extends keyof Basic>(key: K) => (value: Basic[K]) => setDraft(old => ({ ...old, [key]: value }));
  return <EditForm ctx={ctx} onSubmit={() => onSave(draft)}>
    <Text label="姓名" value={draft.name} onChange={set('name')} maxLength={80} />
    <Text label="手机" value={draft.phone} onChange={set('phone')} inputMode="tel" maxLength={40} />
    <Text label="邮箱" value={draft.email} onChange={set('email')} type="email" maxLength={254} />
    <Text label="本科入学年月" value={draft.undergraduate_start} onChange={set('undergraduate_start')} type="month" />
    <Text label="本科毕业年月" value={draft.undergraduate_end} onChange={set('undergraduate_end')} type="month" />
    <Text label="读研入学年份" value={draft.entry_year === null || draft.entry_year === undefined ? '' : String(draft.entry_year)} onChange={v => set('entry_year')(v ? Number(v) : null)} type="number" min={2000} max={2100} />
    <Choice label="推免资格" value={draft.qualification} options={options.qualification} onChange={set('qualification')} />
    <Checks label="申请进展" value={draft.application_progress ?? []} options={options.progress} onChange={set('application_progress')} />
    <Text label="性别（可选）" value={draft.gender} onChange={set('gender')} maxLength={40} />
    <Text label="出生日期（可选）" value={draft.birth_date} onChange={set('birth_date')} type="date" />
    <Text label="民族（可选）" value={draft.ethnicity} onChange={set('ethnicity')} maxLength={80} />
    <Text label="政治面貌（可选）" value={draft.political_status} onChange={set('political_status')} maxLength={80} />
    <Text label="身份证号（可选）" value={draft.id_number} onChange={set('id_number')} maxLength={40} />
  </EditForm>;
}

export function RecordEditor({ record, files, ctx, onSave, onDelete }: {
  record: ResumeRecord; files: FileRecord[]; ctx: Editing; onSave: (record: ResumeRecord) => void; onDelete?: () => void;
}) {
  const [draft, setDraft] = useState(() => structuredClone(record));
  const set = <K extends keyof ResumeRecord>(key: K) => (value: ResumeRecord[K]) => setDraft(old => ({ ...old, [key]: value }));
  const details = obj(draft.details);
  const detail = (key: string, value: unknown) => set('details')({ ...details, [key]: value });
  const education = draft.category === 'education', language = draft.category === 'language';
  return <>
    <EditForm ctx={ctx} onSubmit={() => {
      if (draft.start_month && draft.end_month && draft.start_month > draft.end_month) return ctx.fail('结束时间不能早于开始时间。');
      onSave({ ...draft, name: draft.name.trim() });
    }}>
      <Choice label="类别" value={draft.category} options={Object.keys(categories)} labels={categories} onChange={v => set('category')(v as ResumeRecord['category'])} />
      <Text label="名称" value={draft.name} onChange={set('name')} required />
      <Text label="角色" value={draft.role} onChange={set('role')} />
      <Text label={education ? '本科院校' : '单位'} value={draft.organization} onChange={v => {
        setDraft(old => ({ ...old, organization: v, ...(education ? { details: { ...obj(old.details), school: v } } : {}) }));
      }} />
      <Text label="开始年月" value={draft.start_month} onChange={set('start_month')} type="month" />
      <Text label="结束年月" value={draft.end_month} onChange={set('end_month')} type="month" />
      <Text label="等级或成绩" value={draft.level} onChange={set('level')} />
      {draft.category === 'publication' && <Choice label="成果类型" value={str(details.type)} options={['论文', '专利', '软件著作权', '作品或展演', '其他成果']} onChange={v => detail('type', v)} />}
      {education && <>
        <Text label="本科专业" value={str(details.major) || draft.description?.[0] || ''} onChange={v => setDraft(old => ({ ...old, description: [v, ...(old.description ?? []).slice(1)], details: { ...obj(old.details), major: v } }))} />
        <Text label="成绩" type="number" step="any" min={0} value={str(details.grade_value)} onChange={v => detail('grade_value', v ? Number(v) : null)} />
        <Choice label="计分制" value={str(details.grade_scale)} options={options.gradeScale} onChange={v => detail('grade_scale', v)} />
        <Text label="排名" type="number" min={1} value={str(details.rank)} onChange={v => detail('rank', v ? Number(v) : null)} />
        <Text label="总人数" type="number" min={1} value={str(details.cohort)} onChange={v => detail('cohort', v ? Number(v) : null)} />
        <Choice label="排名口径" value={str(details.rank_basis)} options={options.rankBasis} onChange={v => detail('rank_basis', v)} />
      </>}
      {language && <>
        {draft.source_key === 'section' && <Checks label="外语" value={Array.isArray(details.languages) ? details.languages as string[] : []} options={options.languages} onChange={v => detail('languages', v)} />}
        <Choice label="成绩状态" value={str(details.status) || (draft.level ? '已出成绩' : '成绩待出')} options={['已出成绩', '成绩待出', '计划参加']} onChange={v => detail('status', v)} />
        <Text label="计分制（其他考试必填）" value={str(details.scale)} onChange={v => detail('scale', v)} />
        {/GRE/i.test(draft.name) && <>{['verbal', 'quantitative', 'writing'].map((key, i) => <Text key={key} label={['GRE 语文', 'GRE 数学', 'GRE 写作'][i]} type="number" step="any" value={str(details[key])} onChange={v => detail(key, v)} />)}</>}
      </>}
      {draft.category === 'skill' && draft.source_key === 'section' && <Checks label="技能" value={Array.isArray(details.additional_skills) ? details.additional_skills as string[] : []} options={options.skills} onChange={v => detail('additional_skills', v)} />}
      <Text label="描述" multiline wide value={(draft.description ?? []).join('\n')} onChange={v => set('description')(v.split('\n'))} maxLength={60000} />
      <label className="pb-field wide pb-feature-check"><input type="checkbox" checked={draft.featured} onChange={e => set('featured')(e.target.checked)} />置顶到精选</label>
      {draft.featured && <Text label="精选顺序" type="number" min={0} value={String(draft.featured_order)} onChange={v => set('featured_order')(Number(v))} />}
      <fieldset className="pb-field wide"><legend>证明文件</legend><div className="pb-file-choices">{files.map(file => <label key={file.id}>
        <input type="checkbox" checked={draft.file_ids?.includes(file.id) ?? false} onChange={e => set('file_ids')(e.target.checked ? [...(draft.file_ids ?? []), file.id] : draft.file_ids?.filter(id => id !== file.id))} />{file.filename}
      </label>)}{!files.length && <span className="muted">未上传</span>}</div></fieldset>
    </EditForm>
    {onDelete && <button className="text-button pb-delete" disabled={ctx.saving} type="button" onClick={() => { if (window.confirm('删除这条履历？')) onDelete(); }}>删除这条履历</button>}
  </>;
}
