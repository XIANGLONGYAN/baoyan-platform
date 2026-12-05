import { useId, useState, type FormEvent, type ReactNode } from 'react';
import { Checks, Choice, Chips, FieldError, Line, Lines, Repeat, Tags, Text } from './controls';
import { disciplineGroups, disciplines } from './disciplines';
import { figures, list, num, obj, options, primaryOf, put, rows, scaleMaximum, sec, str, timeline, type Profile, type Section } from './model';

/** Questionnaire contact box, kept next to the profile; never part of the model-facing profile. */
export type Contact = { name: string; phone: string; email: string };
export const contactOf = (record: { original_profile?: { [key: string]: unknown } | null } | null | undefined): Contact => {
  const c = obj(record?.original_profile?.contact);
  return { name: str(c.name), phone: str(c.phone), email: str(c.email) };
};
const phoneShape = /^[0-9+\- ]*$/, emailShape = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export type Editing = {
  save: (apply: (profile: Profile) => void, displayName?: string, contact?: Contact) => void;
  fail: (message: string) => void;
  cancel: () => void;
  /** Marks the open form as changed, so leaving the page asks first. */
  touch: () => void;
  saving: boolean;
  error: string;
  /** First save ever: no confirmed profile carries the consent yet. */
  needsConsent: boolean;
  consent: boolean;
  setConsent: (value: boolean) => void;
};

export function EditForm({ ctx, onSubmit, children, className = '' }: { ctx: Editing; onSubmit: () => void; children: ReactNode; className?: string }) {
  const errorId = useId();
  const submit = (event: FormEvent) => { event.preventDefault(); onSubmit(); };
  // Inputs bubble change; add/remove buttons count as edits too (not 取消).
  return <FieldError.Provider value={{ id: errorId, message: ctx.error }}><form className={`pb-form ${className}`} onSubmit={submit} onChange={ctx.touch}
    onClickCapture={event => { if ((event.target as Element).closest('button[type="button"]:not([data-cancel])')) ctx.touch(); }}>
    {/* Locked while saving: what is sent is what was on screen when 保存 was pressed. */}
    <fieldset className="pb-lock" disabled={ctx.saving} aria-describedby={ctx.error ? errorId : undefined}>
      <div className="pb-form-grid">{children}</div>
      {ctx.needsConsent && <label className="pb-consent"><input type="checkbox" required checked={ctx.consent} onChange={event => ctx.setConsent(event.target.checked)} />
        <span>同意保存我的个人画像并用于智能功能。</span></label>}
    </fieldset>
    {ctx.error && <p id={errorId} className="pb-error" role="alert">{ctx.error}</p>}
    <div className="form-actions">
      <button className="button button--primary" type="submit" disabled={ctx.saving}>{ctx.saving ? '正在保存…' : '保存'}</button>
      <button className="button button--secondary" type="button" data-cancel disabled={ctx.saving} onClick={ctx.cancel}>取消</button>
    </div>
  </form></FieldError.Provider>;
}

const join = (items: string[], separator = '、') => items.filter(Boolean).join(separator);
const numberText = (value: unknown) => num(value) === null ? '' : String(value);
const toNumber = (value: string) => value.trim() === '' ? null : Number(value);

/* ---------- 基本情况 ---------- */

export function BasicView({ profile, name, contact }: { profile: Profile; name: string; contact: Contact }) {
  const b = sec(profile, 'background'), a = sec(profile, 'application'), s = sec(profile, 'supplement');
  const mentors = rows(a.mentors);
  return <dl className="pb-kv">
    <div><dt>姓名</dt><dd>{contact.name || name}</dd></div>
    {contact.phone && <div><dt>手机</dt><dd>{contact.phone}</dd></div>}
    {contact.email && <div><dt>邮箱</dt><dd>{contact.email}</dd></div>}
    {str(b.qualification) && <div><dt>推免资格</dt><dd>{str(b.qualification)}</dd></div>}
    {(str(b.school) || str(b.major)) && <div className="wide"><dt>本科</dt><dd>{join([str(b.school), str(b.major)], ' · ')}</dd></div>}
    {str(b.minor) && <div><dt>辅修</dt><dd>{str(b.minor)}</dd></div>}
    {num(b.entry_year) !== null && <div><dt>申请入学</dt><dd>{String(b.entry_year)} 年</dd></div>}
    {list(a.progress).length > 0 && <div className="wide"><dt>申请进展</dt><dd><Chips items={list(a.progress)} /></dd></div>}
    {mentors.length > 0 && <div className="wide"><dt>导师联系</dt><dd>{mentors.map((m, i) => <span className="pb-block" key={i}>{join([str(m.school), str(m.department), str(m.name), str(m.status)], ' · ')}</span>)}</dd></div>}
    {list(a.result_types).length > 0 && <div className="wide"><dt>已有结果</dt><dd>{join(list(a.result_types))}</dd></div>}
    {str(a.notes) && <div className="wide"><dt>进展备注</dt><dd className="pb-prose">{str(a.notes)}</dd></div>}
    {(str(s.text) || str(s.notes) || list(s.selected).length > 0) && <div className="wide"><dt>其他补充</dt><dd className="pb-prose">{join([...list(s.selected).filter(x => x !== '没有其他补充'), str(s.text), str(s.notes), str(s.uncontacted_targets)], '\n')}</dd></div>}
  </dl>;
}

export function BasicEditor({ profile, contact, fallback, ctx }: { profile: Profile; name: string; contact: Contact; fallback: { school: string; major: string }; ctx: Editing }) {
  const b = sec(profile, 'background'), a = sec(profile, 'application'), s = sec(profile, 'supplement');
  const supplementKey = str(s.text) ? 'text' : 'notes';
  const [draft, setDraft] = useState({
    fullName: contact.name, phone: contact.phone, email: contact.email, school: str(b.school) || fallback.school, major: str(b.major) || fallback.major, entryYear: numberText(b.entry_year),
    qualification: str(b.qualification), minor: str(b.minor), progress: list(a.progress), notes: str(a.notes), supplement: str(s[supplementKey]),
  });
  const set = <K extends keyof typeof draft>(key: K) => (value: (typeof draft)[K]) => setDraft(current => ({ ...current, [key]: value }));
  const submit = () => {
    if (!phoneShape.test(draft.phone.trim())) return ctx.fail('手机只能包含数字、+、- 和空格。');
    if (draft.email.trim() && !emailShape.test(draft.email.trim())) return ctx.fail('邮箱格式不正确。');
    ctx.save(p => {
      const bg = { ...sec(p, 'background') }, ap = { ...sec(p, 'application') }, su = { ...sec(p, 'supplement') };
      put(bg, 'school', draft.school.trim()); put(bg, 'major', draft.major.trim()); put(bg, 'entry_year', toNumber(draft.entryYear));
      put(bg, 'qualification', draft.qualification); put(bg, 'minor', draft.minor.trim());
      put(ap, 'progress', draft.progress); put(ap, 'notes', draft.notes.trim()); put(su, supplementKey, draft.supplement.trim());
      Object.assign(p, { background: bg, application: ap, supplement: su });
    }, undefined, { name: draft.fullName.trim(), phone: draft.phone.trim(), email: draft.email.trim() });
  };
  return <EditForm ctx={ctx} onSubmit={submit}>
    <Text label="姓名" value={draft.fullName} onChange={set('fullName')} maxLength={40} />
    <Text label="手机（可选）" inputMode="tel" value={draft.phone} onChange={set('phone')} maxLength={40} />
    <Text label="邮箱（可选）" inputMode="email" value={draft.email} onChange={set('email')} maxLength={120} />
    <Choice label="推免资格" value={draft.qualification} options={options.qualification} onChange={set('qualification')} />
    <Text label="本科院校" value={draft.school} onChange={set('school')} />
    <Text label="本科专业" value={draft.major} onChange={set('major')} />
    <Text label="读研入学年份" type="number" inputMode="numeric" min={2000} max={2100} step={1} placeholder="例如：2027" value={draft.entryYear} onChange={set('entryYear')} />
    <Text label="辅修（可选）" value={draft.minor} onChange={set('minor')} />
    <Checks label="申请进展" value={draft.progress} options={options.progress} onChange={set('progress')} />
    <Text label="进展备注（可选）" multiline wide value={draft.notes} onChange={set('notes')} />
    <Text label="其他补充（可选）" multiline wide value={draft.supplement} onChange={set('supplement')} />
  </EditForm>;
}

/* ---------- 成绩与语言 ---------- */

export function ScoresView({ profile }: { profile: Profile }) {
  const e = sec(profile, 'english'), { figures: shown, pending } = figures(profile);
  const languages = list(e.languages), abilities = obj(e.self_assessed_abilities);
  return <>
    {shown.length > 0 && <dl className="pb-stats">{shown.map(f => <div key={f.label}><dt>{f.label}</dt><dd>{f.value}{f.unit && <small>{f.unit}</small>}</dd></div>)}</dl>}
    {(languages.length > 0 || pending.length > 0 || str(e.notes)) && <div className={shown.length ? 'pb-after-stats' : ''}><Lines>
      <Line label="外语" show={languages.length > 0}>{languages.map(language => <span className="pb-block" key={language}>{language}{list(abilities[language]).length > 0 && <span className="muted"> · {join(list(abilities[language]))}</span>}</span>)}</Line>
      <Line label="待出成绩" show={pending.length > 0}>{join(pending, '；')}</Line>
      <Line label="补充" show={!!str(e.notes)}><span className="pb-prose">{str(e.notes)}</span></Line>
    </Lines></div>}
  </>;
}

type Exam = { type: string; score: string; scale: string; name: string; verbal: string; quantitative: string; writing: string; rest: Section };
const examLimits: Record<string, number> = { 四级: 710, 六级: 710, 雅思: 9 };

export function ScoresEditor({ profile, ctx }: { profile: Profile; ctx: Editing }) {
  const b = sec(profile, 'background'), e = sec(profile, 'english');
  const [draft, setDraft] = useState({
    grade: numberText(b.grade_value), scale: str(b.grade_scale), rank: numberText(b.rank), cohort: numberText(b.cohort), basis: str(b.rank_basis),
    languages: list(e.languages), notes: str(e.notes),
    exams: Object.entries(obj(e.exams)).map(([type, raw]): Exam => { const x = obj(raw); return { type, score: str(x.score), scale: str(x.scale), name: str(x.name), verbal: str(x.verbal), quantitative: str(x.quantitative), writing: str(x.writing), rest: x }; }),
  });
  const set = <K extends keyof typeof draft>(key: K) => (value: (typeof draft)[K]) => setDraft(current => ({ ...current, [key]: value }));
  const submit = () => {
    const { grade, scale, rank, cohort } = draft;
    if (grade.trim() && !(Number.isFinite(Number(grade)) && Number(grade) >= 0)) return ctx.fail('成绩要填数字。');
    if ([rank, cohort].some(v => v.trim() && !(Number.isInteger(Number(v)) && Number(v) >= 1))) return ctx.fail('排名和总人数要填正整数。');
    if (!!rank.trim() !== !!cohort.trim()) return ctx.fail('排名与总人数要一起填写。');
    if (rank.trim() && Number(rank) > Number(cohort)) return ctx.fail('排名不能大于总人数。');
    if (!!grade.trim() !== !!scale.trim()) return ctx.fail('成绩与计分制要一起填写。');
    if (grade.trim() && scaleMaximum(scale) && Number(grade) > Number(scaleMaximum(scale))) return ctx.fail('成绩不能超过计分制满分。');
    const types = draft.exams.map(x => x.type).filter(Boolean);
    if (types.length !== new Set(types).size) return ctx.fail('同一种考试只填一条。');
    for (const x of draft.exams) {
      if (!x.type) return ctx.fail('请选择考试类型。');
      const limit = x.type === '托福' ? (x.scale === '6分制' ? 6 : 120) : examLimits[x.type];
      const bad = x.type === 'GRE'
        ? [x.verbal, x.quantitative].some(v => v && !(Number.isInteger(Number(v)) && +v >= 130 && +v <= 170)) || (x.writing && !(+x.writing >= 0 && +x.writing <= 6 && Number.isInteger(+x.writing * 2)))
        : x.score && (!Number.isFinite(Number(x.score)) || +x.score < 0 || (limit !== undefined && +x.score > limit));
      if (bad) return ctx.fail(`请核对“${x.type}”的分数。`);
    }
    ctx.save(p => {
      const bg = { ...sec(p, 'background') }, en = { ...sec(p, 'english') };
      put(bg, 'grade_value', toNumber(grade)); put(bg, 'grade_scale', scale.trim()); put(bg, 'rank', toNumber(rank)); put(bg, 'cohort', toNumber(cohort)); put(bg, 'rank_basis', draft.basis);
      const exams: Section = {};
      for (const x of draft.exams) {
        const released = x.type === 'GRE' ? !!(x.verbal && x.quantitative) : !!x.score;
        const status = released ? '已出成绩' : str(x.rest.status) && str(x.rest.status) !== '已出成绩' ? str(x.rest.status) : '成绩待出';
        const value: Section = { ...x.rest, status };
        for (const key of ['score', 'scale', 'name', 'verbal', 'quantitative', 'writing'] as const) { delete value[key]; if (x[key].trim()) value[key] = x[key].trim(); }
        exams[x.type] = value;
      }
      let languages = draft.languages;
      // As in the questionnaire: recording an English test implies English.
      if (draft.exams.some(x => x.type !== '其他考试') && !languages.includes('英语')) languages = [...languages.filter(l => l !== '暂无可补充信息'), '英语'];
      if (Object.keys(exams).length || Object.keys(obj(en.exams)).length) en.exams = exams;
      put(en, 'languages', languages); put(en, 'notes', draft.notes.trim());
      Object.assign(p, { background: bg, english: en });
    });
  };
  return <EditForm ctx={ctx} onSubmit={submit} className="score-form">
    <div className="pb-field">
      <label htmlFor="pb-grade">成绩</label>
      <div className="pair"><input id="pb-grade" inputMode="decimal" value={draft.grade} onChange={event => set('grade')(event.target.value)} />
        <span aria-hidden="true">/</span><input aria-label="计分制" list="pb-grade-scales" placeholder="100分制" value={draft.scale} onChange={event => set('scale')(event.target.value)} maxLength={300} /></div>
      <datalist id="pb-grade-scales">{options.gradeScale.map(option => <option key={option} value={option} />)}</datalist>
    </div>
    <div className="pb-field">
      <label htmlFor="pb-rank">排名</label>
      <div className="pair"><input id="pb-rank" type="number" inputMode="numeric" min={1} step={1} value={draft.rank} onChange={event => set('rank')(event.target.value)} />
        <span aria-hidden="true">/</span><input aria-label="总人数" type="number" inputMode="numeric" min={1} step={1} value={draft.cohort} onChange={event => set('cohort')(event.target.value)} /></div>
    </div>
    <Choice label="排名口径" value={draft.basis} options={options.rankBasis} onChange={set('basis')} />
    <Checks label="外语" value={draft.languages} options={options.languages} onChange={set('languages')} />
    <Repeat<Exam> label="考试成绩" items={draft.exams} onChange={set('exams')} addLabel="添加一项"
      create={() => ({ type: '', score: '', scale: '', name: '', verbal: '', quantitative: '', writing: '', rest: {} })}
      render={(x, update) => <>
        <select aria-label="考试" value={x.type} onChange={event => update({ ...x, type: event.target.value })}>
          <option value="">考试</option>{[...options.exams, ...(x.type && !options.exams.includes(x.type) ? [x.type] : [])].map(o => <option key={o} value={o}>{o}</option>)}
        </select>
        {x.type === '其他考试' && <input aria-label="考试名称" placeholder="考试名称" value={x.name} maxLength={300} onChange={event => update({ ...x, name: event.target.value })} />}
        {x.type === 'GRE' ? <>
          <input aria-label="GRE Verbal" placeholder="V" inputMode="numeric" value={x.verbal} onChange={event => update({ ...x, verbal: event.target.value })} />
          <input aria-label="GRE Quantitative" placeholder="Q" inputMode="numeric" value={x.quantitative} onChange={event => update({ ...x, quantitative: event.target.value })} />
          <input aria-label="GRE Analytical Writing" placeholder="AW" inputMode="decimal" value={x.writing} onChange={event => update({ ...x, writing: event.target.value })} />
        </> : <input aria-label={`${x.type || '考试'}成绩`} placeholder="成绩" inputMode="decimal" value={x.score} onChange={event => update({ ...x, score: event.target.value })} />}
        {x.type === '托福' && <select aria-label="托福计分制" value={x.scale} onChange={event => update({ ...x, scale: event.target.value })}><option value="">计分制</option><option>120分制</option><option>6分制</option></select>}
        {x.type === '其他考试' && <input aria-label="计分制" placeholder="计分制" value={x.scale} maxLength={300} onChange={event => update({ ...x, scale: event.target.value })} />}
      </>} />
    <Text label="外语补充（可选）" multiline wide value={draft.notes} onChange={set('notes')} />
  </EditForm>;
}

/* ---------- 经历与成果 ---------- */

export function ExperienceView({ profile }: { profile: Profile }) {
  const x = sec(profile, 'experience'), skills = sec(profile, 'skills'), materials = sec(profile, 'materials');
  const groups = timeline(x);
  const skillItems = list(skills.additional_skills).filter(s => s !== '暂无其他补充');
  const materialItems = list(materials.willing_to_provide).filter(s => s !== '暂不提供其他材料');
  return <>
    {groups.length > 0 && <ol className="pb-years">{groups.map(group => <li key={group.year || 'none'}>
      <span className="pb-year">{group.year}</span>
      <ol className="pb-items">{group.entries.map(entry => <li key={entry.key} className={entry.current ? 'is-current' : ''}>
        <div className="pb-meta"><span className="pb-kind">{entry.kind}</span>{entry.when && <time>{entry.when}</time>}</div>
        <strong>{entry.title}</strong>
        {entry.detail && <p>{entry.detail}</p>}
        {entry.outcomes.map(outcome => <p key={outcome} className="pb-outcome">{outcome}</p>)}
      </li>)}</ol>
    </li>)}</ol>}
    {groups.length === 0 && str(x.status) === '暂无相关经历或成果' && <p className="pb-plain">暂无相关经历或成果</p>}
    {(str(x.manual_story) || skillItems.length > 0 || str(skills.details) || str(skills.notes) || materialItems.length > 0 || str(materials.notes)) && <div className={groups.length ? 'pb-after-list' : ''}><Lines>
      <Line label="经历自述" show={!!str(x.manual_story)}><span className="pb-prose">{str(x.manual_story)}</span></Line>
      <Line label="技能" show={skillItems.length > 0 || !!str(skills.details) || !!str(skills.notes)}>{skillItems.length > 0 && <Chips items={skillItems} />}{join([str(skills.details), str(skills.notes)], '\n') && <span className="pb-prose pb-block">{join([str(skills.details), str(skills.notes)], '\n')}</span>}</Line>
      <Line label="可提供材料" show={materialItems.length > 0 || !!str(materials.notes)}>{join([join(materialItems), str(materials.notes)], '；')}</Line>
    </Lines></div>}
  </>;
}

type Project = { name: string; period: string; type: string; organization: string; role: string; topic: string; contribution: string; rest: Section };
type Outcome = { type: string; name: string; status: string; contribution: string; rest: Section };

export function ExperienceEditor({ profile, ctx }: { profile: Profile; ctx: Editing }) {
  const x = sec(profile, 'experience'), skills = sec(profile, 'skills'), materials = sec(profile, 'materials');
  const [draft, setDraft] = useState({
    status: str(x.status), story: str(x.manual_story),
    projects: rows(x.projects).map((p): Project => ({ name: str(p.name), period: str(p.period), type: list(p.types)[0] || '', organization: str(p.organization), role: str(p.role), topic: str(p.topic), contribution: str(p.contribution), rest: p })),
    outcomes: rows(x.independent_outcomes).map((o): Outcome => ({ type: str(o.type), name: str(o.name), status: str(o.status), contribution: str(o.contribution), rest: o })),
    skills: list(skills.additional_skills), details: str(skills.details) || str(skills.notes), materials: list(materials.willing_to_provide), materialNotes: str(materials.notes),
  });
  const set = <K extends keyof typeof draft>(key: K) => (value: (typeof draft)[K]) => setDraft(current => ({ ...current, [key]: value }));
  const skillKey = str(skills.details) || !str(skills.notes) && 'details' in skills ? 'details' : 'notes';
  const submit = () => ctx.save(p => {
    const ex = { ...sec(p, 'experience') }, sk = { ...sec(p, 'skills') }, ma = { ...sec(p, 'materials') };
    const projects = draft.projects.filter(r => r.name.trim() || r.topic.trim() || r.contribution.trim()).map(r => {
      const types = list(r.rest.types);
      return { ...r.rest, id: str(r.rest.id) || crypto.randomUUID(), name: r.name.trim(), period: r.period.trim(), organization: r.organization.trim(), role: r.role.trim(),
        topic: r.topic.trim(), contribution: r.contribution.trim(), types: r.type ? [r.type, ...types.filter(t => t !== r.type)] : types };
    });
    const outcomes = draft.outcomes.filter(r => r.name.trim()).map(r => ({ ...r.rest, type: r.type.trim(), name: r.name.trim(), status: r.status.trim(), contribution: r.contribution.trim() }));
    const status = projects.length || outcomes.length ? '有相关经历或成果' : draft.status;
    put(ex, 'status', status); put(ex, 'manual_story', draft.story.trim()); put(ex, 'projects', projects); put(ex, 'independent_outcomes', outcomes);
    put(sk, 'additional_skills', draft.skills); put(sk, skillKey, draft.details.trim());
    put(ma, 'willing_to_provide', draft.materials); put(ma, 'notes', draft.materialNotes.trim());
    Object.assign(p, { experience: ex, skills: sk, materials: ma });
  });
  return <EditForm ctx={ctx} onSubmit={submit}>
    <Choice label="经历情况" value={draft.status} options={options.experienceStatus} onChange={set('status')} />
    <Repeat<Project> label="经历" items={draft.projects} onChange={set('projects')} addLabel="添加经历"
      create={() => ({ name: '', period: '', type: '', organization: '', role: '', topic: '', contribution: '', rest: {} })}
      render={(r, update, index) => <div className="pb-subgrid">
        <Text label="名称" value={r.name} onChange={name => update({ ...r, name })} />
        <Text label="时间" placeholder="例如：2025.03 – 至今" value={r.period} onChange={period => update({ ...r, period })} />
        <Choice label="类型" value={r.type} options={options.experienceTypes} onChange={type => update({ ...r, type })} />
        <Text label="单位（可选）" value={r.organization} onChange={organization => update({ ...r, organization })} />
        <Text label="角色（可选）" value={r.role} onChange={role => update({ ...r, role })} />
        <Text label="内容（可选）" value={r.topic} onChange={topic => update({ ...r, topic })} />
        <Text label="本人贡献" multiline wide value={r.contribution} onChange={contribution => update({ ...r, contribution })} key={`c${index}`} />
      </div>} />
    <Repeat<Outcome> label="独立成果" items={draft.outcomes} onChange={set('outcomes')} addLabel="添加成果"
      create={() => ({ type: '', name: '', status: '', contribution: '', rest: {} })}
      render={(r, update) => <div className="pb-subgrid">
        <Choice label="类型" value={r.type} options={options.outcomeTypes} onChange={type => update({ ...r, type })} />
        <Text label="名称" value={r.name} onChange={name => update({ ...r, name })} />
        <Text label="状态或奖项" value={r.status} onChange={status => update({ ...r, status })} />
        <Text label="本人贡献（可选）" value={r.contribution} onChange={contribution => update({ ...r, contribution })} />
      </div>} />
    <Text label="经历自述（可选）" multiline wide value={draft.story} onChange={set('story')} />
    <Checks label="技能" value={draft.skills} options={options.skills} onChange={set('skills')} />
    <Text label="技能说明（可选）" multiline wide value={draft.details} onChange={set('details')} />
    <Checks label="可提供材料" value={draft.materials} options={options.materials} onChange={set('materials')} />
    <Text label="材料备注（可选）" wide value={draft.materialNotes} onChange={set('materialNotes')} />
  </EditForm>;
}

/* ---------- 研究兴趣 ---------- */

export function InterestsView({ profile }: { profile: Profile }) {
  const i = sec(profile, 'interests'), m = sec(profile, 'methods'), t = sec(profile, 'transition');
  const domains = list(obj(i.future_goal).priority_domains), topics = list(i.accepted_topics);
  const methods = list(m.accepted_methods), excluded = [...list(i.excluded_topics), ...list(i.excluded_activities)];
  const target = str(t.cross_scope) === '想跨到其他学科' ? str(obj(t.target_discipline).name) || str(t.target_name) : '';
  return <dl className="pb-lines pb-groups">
    <Line label="明确程度" show={!!str(i.clarity)}>{str(i.clarity)}</Line>
    <Line label="领域" show={domains.length > 0}><Chips items={domains} primary={domains[0]} /></Line>
    <Line label="方向" show={topics.length > 0}><Chips items={topics} primary={str(i.preferred_topic)} /></Line>
    <Line label="具体想法" show={!!str(i.custom_topic)}><span className="pb-prose">{str(i.custom_topic)}</span></Line>
    <Line label="探索线索" show={list(i.exploration_clues).length > 0}><Chips items={list(i.exploration_clues)} /></Line>
    <Line label="不想做" show={excluded.length > 0}>{join(excluded)}</Line>
    <Line label="方法" show={methods.length > 0}><Chips items={methods} primary={primaryOf(m, 'preferred_method')} /></Line>
    <Line label="学习新方法" show={!!str(m.learning_willingness)}>{str(m.learning_willingness)}</Line>
    <Line label="跨方向" show={!!str(t.cross_scope) || !!target || !!str(t.attitude)}>{join([str(t.cross_scope), target, str(t.attitude)], ' · ')}</Line>
  </dl>;
}

export function InterestsEditor({ profile, ctx }: { profile: Profile; ctx: Editing }) {
  const i = sec(profile, 'interests'), m = sec(profile, 'methods'), t = sec(profile, 'transition');
  const [draft, setDraft] = useState({
    clarity: str(i.clarity), domains: list(obj(i.future_goal).priority_domains), topics: list(i.accepted_topics), custom: str(i.custom_topic),
    methods: list(m.accepted_methods), primary: primaryOf(m, 'preferred_method'), scope: str(t.cross_scope), attitude: str(t.attitude),
    discipline: str(obj(t.target_discipline).id), group: str(obj(t.target_discipline).group),
  });
  const choices = disciplines.filter(item => item.group === draft.group);
  const set = <K extends keyof typeof draft>(key: K) => (value: (typeof draft)[K]) => setDraft(current => ({ ...current, [key]: value }));
  const submit = () => {
    const chosen = disciplines.find(item => item.id === draft.discipline);
    if (draft.scope === '想跨到其他学科' && !chosen) return ctx.fail('请选择想转向的学科。');
    ctx.save(p => {
    const it = { ...sec(p, 'interests') }, me = { ...sec(p, 'methods') }, tr = { ...sec(p, 'transition') };
    const goal = { ...obj(it.future_goal) };
    put(goal, 'priority_domains', draft.domains);
    if (Array.isArray(goal.domain_ranking)) goal.domain_ranking = list(goal.domain_ranking).filter(d => draft.domains.includes(d));
    if (Object.keys(goal).length || 'future_goal' in it) it.future_goal = goal;
    put(it, 'clarity', draft.clarity); put(it, 'accepted_topics', draft.topics); put(it, 'custom_topic', draft.custom.trim());
    const primary = draft.methods.includes(draft.primary) ? draft.primary : '';
    put(me, 'accepted_methods', draft.methods); put(me, 'primary', primary);
    if ('preferred_method' in me) me.preferred_method = primary || null;
    put(tr, 'cross_scope', draft.scope); put(tr, 'attitude', draft.attitude);
    // Written exactly as the questionnaire writes it; mentor matching requires target_discipline.id.
    const previous = obj(tr.target_discipline);
    if (draft.scope === '想跨到其他学科' && chosen) {
      if (chosen.id !== str(previous.id) || previous.selection_source !== 'user_selected') {
        tr.target_discipline = { ...chosen, selection_source: 'user_selected' };
        if ('unconfirmed_ai_suggestions' in tr) tr.unconfirmed_ai_suggestions = null;
      }
    } else if (str(previous.id) && !(draft.scope === '本专业及相近领域' && previous.selection_source === 'major_suggestion')) {
      // A target chosen for crossing over no longer applies; a suggestion from the own major stays.
      tr.target_discipline = {};
      if ('unconfirmed_ai_suggestions' in tr) tr.unconfirmed_ai_suggestions = null;
    }
    if (draft.scope !== '想跨到其他学科') put(tr, 'target_name', '');
    Object.assign(p, { interests: it, methods: me, transition: tr });
    });
  };
  return <EditForm ctx={ctx} onSubmit={submit}>
    <Choice label="明确程度" value={draft.clarity} options={options.clarity} onChange={set('clarity')} wide />
    <Tags label="领域" value={draft.domains} onChange={set('domains')} placeholder="例如：新闻传播学" />
    <Tags label="方向" value={draft.topics} onChange={set('topics')} placeholder="例如：平台治理" />
    <Text label="具体想法（可选）" multiline wide value={draft.custom} onChange={set('custom')} />
    <Checks label="方法" value={draft.methods} options={options.methods} onChange={set('methods')} />
    <Choice label="首选方法" value={draft.primary} options={draft.methods} onChange={set('primary')} />
    <Choice label="跨方向" value={draft.scope} options={options.crossScope} onChange={set('scope')} />
    {draft.scope === '想跨到其他学科' && <>
      <Choice label="目标学科门类" value={draft.group} options={disciplineGroups}
        onChange={group => setDraft(current => ({ ...current, group, discipline: disciplines.find(item => item.id === current.discipline)?.group === group ? current.discipline : '' }))} />
      <Choice label="目标学科" value={draft.discipline} options={choices.map(item => item.id)} labels={Object.fromEntries(disciplines.map(item => [item.id, item.name]))} onChange={set('discipline')} />
    </>}
    <Choice label="对新方向的态度" value={draft.attitude} options={options.attitude} onChange={set('attitude')} wide />
  </EditForm>;
}

/* ---------- 目标与偏好 ---------- */

/** The questionnaire's entry for a condition the student writes in their own words. */
const WRITTEN_CONDITION = '其他条件稍后补充';
const guidanceKeys = [['style', '指导方式'], ['topic_choice', '选题'], ['pace', '节奏'], ['support', '支持'], ['boundaries', '边界']] as const;
const flat = (value: unknown) => Array.isArray(value) ? join(list(value)) : str(value);

export function GoalsView({ profile, group = "all" }: { profile: Profile; group?: "all" | "study" | "preferences" }) {
  const path = sec(profile, 'path'), goal = sec(profile, 'goal'), career = sec(profile, 'career'), pr = sec(profile, 'priorities'), g = sec(profile, 'guidance');
  const loc = sec(profile, 'location'), strategy = sec(profile, 'strategy'), c = sec(profile, 'constraints');
  const paths = list(path.accepted_paths), factors = list(pr.selected).length ? list(pr.selected) : list(pr.important_factors);
  const regions = list(loc.preferred_regions).length ? list(loc.preferred_regions) : list(loc.preferred);
  const avoid = list(loc.excluded_regions).length ? list(loc.excluded_regions) : list(loc.excluded);
  const guidance = [...guidanceKeys.map(([key, label]) => flat(g[key]) && `${label}：${flat(g[key])}`), str(g.notes)].filter(Boolean) as string[];
  const hard = Object.entries(obj(c.hard_constraints)).map(([name, value]) =>
    name === WRITTEN_CONDITION ? str(obj(value).description) : str(obj(value).description) ? `${name}：${str(obj(value).description)}` : name);
  return <dl className="pb-lines">
    <Line label="升学路径" show={group !== "preferences" && (paths.length > 0)}><Chips items={paths} primary={primaryOf(path, 'preferred_path')} />{str(path.after_master) && <span className="pb-block muted">{str(path.after_master)}</span>}</Line>
    <Line label="想了解" show={group !== "preferences" && (list(goal.goals).length > 0)}>{join(list(goal.goals))}</Line>
    <Line label="长期发展" show={group !== "preferences" && (list(career.routes).length > 0 || !!str(career.notes))}>{join([join(list(career.routes)), flat(career.job_types), str(career.public_path), str(career.notes)], '；')}</Line>
    <Line label="看重" show={group !== "study" && (factors.length > 0)}><Chips items={factors} primary={primaryOf(pr, 'top_factor')} /></Line>
    <Line label="指导期望" show={group !== "study" && (guidance.length > 0)}>{guidance.map(item => <span className="pb-block" key={item}>{item}</span>)}</Line>
    <Line label="地区" show={group !== "study" && (!!str(loc.mode) || regions.length > 0)}>{regions.length ? join(regions, ' · ') : str(loc.mode)}{avoid.length > 0 && <span className="pb-block muted">避开：{join(avoid)}</span>}{str(loc.notes) && <span className="pb-block">{str(loc.notes)}</span>}</Line>
    <Line label="申请策略" show={group !== "study" && (!!str(strategy.strategy))}>{str(strategy.strategy)}</Line>
    <Line label="硬性条件" show={group !== "study" && (!!str(c.mode))}>{str(c.mode) === '有必须满足的条件' ? join([join(hard), str(c.description)], '；') || str(c.mode) : str(c.mode)}</Line>
  </dl>;
}

export function GoalsEditor({ profile, ctx, group = "all" }: { profile: Profile; ctx: Editing; group?: "all" | "study" | "preferences" }) {
  const path = sec(profile, 'path'), goal = sec(profile, 'goal'), career = sec(profile, 'career'), pr = sec(profile, 'priorities'), g = sec(profile, 'guidance');
  const loc = sec(profile, 'location'), strategy = sec(profile, 'strategy'), c = sec(profile, 'constraints');
  const [draft, setDraft] = useState({
    paths: list(path.accepted_paths), pathPrimary: primaryOf(path, 'preferred_path'), goals: list(goal.goals), career: list(career.routes), careerNotes: str(career.notes),
    factors: list(pr.selected).length ? list(pr.selected) : list(pr.important_factors), factorPrimary: primaryOf(pr, 'top_factor'), guidance: str(g.notes),
    mode: str(loc.mode), regions: list(loc.preferred_regions).length ? list(loc.preferred_regions) : list(loc.preferred), locationNotes: str(loc.notes),
    strategy: str(strategy.strategy), constraint: str(c.mode),
    constraintText: str(obj(obj(c.hard_constraints)[WRITTEN_CONDITION]).description) || str(c.description),
  });
  const set = <K extends keyof typeof draft>(key: K) => (value: (typeof draft)[K]) => setDraft(current => ({ ...current, [key]: value }));
  const submit = () => {
    const others = Object.keys(obj(c.hard_constraints)).filter(name => name !== WRITTEN_CONDITION);
    if (group !== 'study' && draft.constraint === '有必须满足的条件' && !draft.constraintText.trim() && !others.length) return ctx.fail('请写明必须满足的条件。');
    ctx.save(p => {
      const pa = { ...sec(p, 'path') }, go = { ...sec(p, 'goal') }, ca = { ...sec(p, 'career') }, pi = { ...sec(p, 'priorities') }, gu = { ...sec(p, 'guidance') };
      const lo = { ...sec(p, 'location') }, st = { ...sec(p, 'strategy') }, co = { ...sec(p, 'constraints') };
      const pathPrimary = draft.paths.includes(draft.pathPrimary) ? draft.pathPrimary : '';
      put(pa, 'accepted_paths', draft.paths); put(pa, 'primary', pathPrimary);
      if ('preferred_path' in pa) pa.preferred_path = pathPrimary || null;
      put(go, 'goals', draft.goals); put(ca, 'routes', draft.career); put(ca, 'notes', draft.careerNotes.trim());
      const factorPrimary = draft.factors.includes(draft.factorPrimary) ? draft.factorPrimary : '';
      put(pi, 'selected', draft.factors); put(pi, 'primary', factorPrimary);
      if ('important_factors' in pi) pi.important_factors = draft.factors;
      if ('top_factor' in pi) pi.top_factor = factorPrimary || null;
      put(gu, 'notes', draft.guidance.trim());
      put(lo, 'mode', draft.mode); put(lo, 'notes', draft.locationNotes.trim());
      put(lo, 'preferred_regions', draft.mode === '有地区偏好或限制' ? draft.regions : []);
      put(st, 'strategy', draft.strategy);
      put(co, 'mode', draft.constraint);
      // A written condition is a hard_constraints entry, as the questionnaire writes it and mentor matching requires;
      // the old top-level description moves into that entry.
      const hard = { ...obj(co.hard_constraints) }, text = draft.constraintText.trim();
      if (draft.constraint === '有必须满足的条件' && text) hard[WRITTEN_CONDITION] = { ...obj(hard[WRITTEN_CONDITION]), description: text };
      else delete hard[WRITTEN_CONDITION];
      // Conditions the user just removed must not keep acting as hard limits downstream.
      put(co, 'hard_constraints', draft.constraint === '有必须满足的条件' ? hard : {});
      put(co, 'description', '');
      if (group !== 'preferences') Object.assign(p, { path: pa, goal: go, career: ca });
      if (group !== 'study') Object.assign(p, { priorities: pi, guidance: gu, location: lo, strategy: st, constraints: co });
    });
  };
  return <EditForm ctx={ctx} onSubmit={submit}>
    {group !== "preferences" && <><Checks label="升学路径" value={draft.paths} options={options.paths} onChange={set('paths')} />
    <Choice label="最倾向" value={draft.pathPrimary} options={draft.paths} onChange={set('pathPrimary')} />
    <Checks label="想了解" value={draft.goals} options={options.goals} onChange={set('goals')} />
    <Checks label="长期发展" value={draft.career} options={options.career} onChange={set('career')} />
    <Text label="发展备注（可选）" wide value={draft.careerNotes} onChange={set('careerNotes')} />
    </>}{group !== "study" && <><Checks label="看重" value={draft.factors} options={options.priorities} onChange={set('factors')} />
    <Choice label="最看重" value={draft.factorPrimary} options={draft.factors} onChange={set('factorPrimary')} />
    <Text label="指导期望（可选）" multiline wide value={draft.guidance} onChange={set('guidance')} />
    <Choice label="地区" value={draft.mode} options={options.locationMode} onChange={set('mode')} />
    {draft.mode === '有地区偏好或限制' && <Tags label="优先地区" value={draft.regions} onChange={set('regions')} placeholder="例如：上海" />}
    <Text label="地区备注（可选）" wide value={draft.locationNotes} onChange={set('locationNotes')} />
    <Choice label="申请策略" value={draft.strategy} options={options.strategy} onChange={set('strategy')} wide />
    <Choice label="硬性条件" value={draft.constraint} options={options.constraintsMode} onChange={set('constraint')} />
    {draft.constraint === '有必须满足的条件' && <Text label="必须满足的条件" multiline wide value={draft.constraintText} onChange={set('constraintText')} />}
  </>}</EditForm>;
}

