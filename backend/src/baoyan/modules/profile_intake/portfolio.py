"""Versioned facts. Legacy student_profile is a projection, never a second editable copy."""
from __future__ import annotations

from copy import deepcopy
import re
from uuid import NAMESPACE_URL, uuid5

from .schemas import StudentProfile, Basic, ResumeRecord, CATEGORIES

FACT_SECTIONS = ('background', 'english', 'experience', 'skills')


def category_for(value):
    text = str(value)
    if '课程论文' in text:
        return 'research'
    for words, category in [(('奖学金', '荣誉'), 'honor'), (('竞赛', '获奖'), 'competition'), (('论文', '专利', '成果'), 'publication'),
                            (('实习',), 'internship'), (('学生工作', '社团'), 'student_work'), (('科研', '研究'), 'research')]:
        if any(word in text for word in words):
            return category
    return 'project'


def months(value):
    found = re.findall(r'((?:19|20)\d{2})[年./-](0?[1-9]|1[0-2])(?:月|(?=\D|$))', str(value or ''))
    return [f'{year}-{int(month):02d}' for year, month in found]


def experience_description(details):
    """The displayed points mirror structured project fields, up to the record limit."""
    points = [str(details[k]) for k in ('topic', 'contribution') if details.get(k)]
    return (points + [str(task) for task in details.get('tasks') or []])[:40]


def from_student(student, original, previous_basic=None, previous_records=(), changed=None):
    """Replace only changed questionnaire blocks; stable slots avoid duplicate imports on retries."""
    data = student.model_dump(mode='json')
    basic = (previous_basic or Basic()).model_copy(deep=True)
    contact = (original or {}).get('contact', {})
    if isinstance(contact, dict):
        for k in ('name', 'phone', 'email'):
            if k in contact:
                setattr(basic, k, str(contact[k]) if contact[k] is not None else '')
    basic.entry_year = student.background.entry_year
    basic.qualification = student.background.qualification
    basic.application_progress = student.application.progress
    changed = set(FACT_SECTIONS if changed is None else changed)
    records = [r.model_copy(deep=True) for r in previous_records if (r.source_section or section_for(r)) not in changed]
    prior = {(r.source_section, r.source_key): r for r in previous_records}

    def add(section, key, category, name, raw, **kwargs):
        # Free-text questionnaire answers were never length- or order-checked; keep what fits and never fail
        # a save or the startup migration over one answer (a reversed period keeps only its start).
        for field in ('role', 'organization', 'level'):
            if field in kwargs:
                kwargs[field] = str(kwargs[field] or '')[:300]
        if kwargs.get('start_month') and kwargs.get('end_month') and kwargs['start_month'] > kwargs['end_month']:
            kwargs['end_month'] = ''
        old = prior.get((section, key))
        record = ResumeRecord(id=old.id if old else uuid5(NAMESPACE_URL, 'profile-record:' + section + ':' + key),
                              category=category, name=str(name or CATEGORIES[category])[:300], details=deepcopy(raw),
                              source_section=section, source_key=key, **kwargs)
        if old:
            record.file_ids, record.featured, record.featured_order = old.file_ids, old.featured, old.featured_order
        elif category in ('research', 'competition', 'honor') and sum(r.featured for r in records) < 4:
            record.featured, record.featured_order = True, sum(r.featured for r in records)
        records.append(record)

    if 'background' in changed:
        raw = {k: v for k, v in data['background'].items() if k not in ('entry_year', 'qualification')}
        if raw != {k: v for k, v in StudentProfile().model_dump()['background'].items() if k not in ('entry_year', 'qualification')}:
            add('background', 'section', 'education', raw.get('school') or '本科教育', raw, organization=raw.get('school', ''), description=[raw['major']] if raw.get('major') else [])
    if 'english' in changed:
        raw = deepcopy(data['english']); exams = raw.pop('exams', {})
        if raw != StudentProfile().model_dump()['english']:
            add('english', 'section', 'language', '语言信息', raw, description=[raw['notes']] if raw.get('notes') else [])
        for key, exam in exams.items():
            add('english', 'exam:' + key, 'language', key, exam if isinstance(exam, dict) else {'value': exam}, level=str(exam.get('score', '')) if isinstance(exam, dict) else str(exam))
    if 'experience' in changed:
        raw = deepcopy(data['experience']); projects = raw.pop('projects', []); outcomes = raw.pop('independent_outcomes', [])
        if raw != {k: v for k, v in StudentProfile().model_dump()['experience'].items() if k not in ('projects', 'independent_outcomes')}:
            add('experience', 'section', 'project', '经历自述', raw, description=[raw['manual_story']] if raw.get('manual_story') else [])
        for prefix, items in [('project', projects), ('outcome', outcomes)]:
            for index, item in enumerate(items):
                period = months(item.get('period', item.get('date', '')))
                add('experience', f'{prefix}:{index}', category_for(item.get('types', item.get('type', ''))), item.get('name'), item,
                    role=str(item.get('role', item.get('authorship', ''))), organization=str(item.get('organization', item.get('venue', ''))),
                    description=experience_description(item), level=str(item.get('award', item.get('level', ''))),
                    start_month=period[0] if period and prefix == 'project' else '',
                    end_month=period[-1] if period and (len(period) > 1 or prefix == 'outcome') else '')
    if 'skills' in changed and data['skills'] != StudentProfile().model_dump()['skills']:
        add('skills', 'section', 'skill', '技能', data['skills'], description=[data['skills']['notes']] if data['skills'].get('notes') else [])
    if not previous_records:
        def strength(record):
            level = record.level
            scope = next((score for word, score in [('国际', 500), ('国家', 400), ('全国', 400), ('省', 300), ('市', 200), ('校', 100)] if word in level), 0)
            prize = next((score for word, score in [('特等', 40), ('一等', 30), ('二等', 20), ('三等', 10)] if word in level), 0)
            return scope + prize if record.category in ('competition', 'honor') else (350 if any(w in record.role for w in ('负责', '主持', '第一')) else 150)
        candidates = sorted((r for r in records if r.category in ('research', 'competition', 'honor')), key=strength, reverse=True)[:4]
        for record in records:
            record.featured = record in candidates
            record.featured_order = candidates.index(record) if record in candidates else 0
    return Basic.model_validate(basic.model_dump()), records


def section_for(record):
    return {'education': 'background', 'language': 'english', 'skill': 'skills'}.get(record.category, 'experience')


def project(student, basic, records):
    """Project canonical entries to the unchanged questionnaire/Node contract."""
    data = student.model_dump(mode='json')
    empty = StudentProfile().model_dump(mode='json')
    for section in FACT_SECTIONS:
        data[section] = deepcopy(empty[section])
    education = [r for r in records if (r.source_section or section_for(r)) == 'background']
    primary = next((r for r in education if r.source_section == 'background'), education[0] if education else None)
    for r in records:
        section = r.source_section or section_for(r)
        raw = deepcopy(r.details)
        if section == 'background' and primary and r.id != primary.id:
            raw.update(school=r.organization, major=r.description[0] if r.description else '')
            r.details = raw
            continue
        if r.source_key == 'section':
            if section == 'background':
                raw['school'] = r.organization
                raw['major'] = r.description[0] if r.description else ''
            elif section == 'experience':
                raw['manual_story'] = '\n'.join(r.description)
            elif section in ('skills', 'english'):
                raw['notes'] = '\n'.join(r.description)
            data[section].update(raw)
        elif section == 'background':
            data[section].update(raw)
            data[section]['school'] = r.organization
            data[section]['major'] = r.description[0] if r.description else ''
        elif section == 'english':
            if not r.source_section:
                raw.setdefault('status', '已出成绩' if r.level else '成绩待出')
            if r.level or 'score' in raw:
                raw['score'] = r.level
            data[section].setdefault('exams', {})[r.name] = raw
            if not data[section]['languages'] and not r.source_section:
                data[section]['languages'] = ['英语'] if re.search('英语|六级|四级|雅思|托福|CET|IELTS|TOEFL', r.name, re.I) else [r.name]
        elif section == 'skills':
            data[section]['notes'] = '\n'.join(filter(None, [data[section]['notes'], r.name, *r.description]))
        else:
            raw['name'] = r.name
            if not r.source_section:
                if r.category in ('competition', 'honor', 'publication'):
                    raw.setdefault('type', {'competition': '竞赛获奖', 'honor': '奖学金与荣誉', 'publication': '论文与成果'}[r.category])
                else:
                    raw.setdefault('types', [{'research': '科研与学术研究', 'project': '项目与实践', 'internship': '专业实践与实习', 'student_work': '学生工作'}.get(r.category, '项目与实践')])
            for key, value in [('authorship' if 'authorship' in raw else 'role', r.role), ('venue' if 'venue' in raw else 'organization', r.organization)]:
                if value or key in raw:
                    raw[key] = value
            old_months = months(raw.get('period', raw.get('date', '')))
            original_months = ([old_months[0], old_months[-1] if len(old_months) > 1 else ''] if not r.source_key.startswith('outcome:') else ['', old_months[-1]]) if old_months else ['', '']
            if [r.start_month, r.end_month] != original_months:
                raw['period'] = ' – '.join(filter(None, [r.start_month, r.end_month]))
                if r.category in ('competition', 'honor', 'publication'):
                    raw['date'] = r.end_month or r.start_month
            # Empty points/level also represent an intentional edit: do not resurrect old details.
            if r.description != experience_description(r.details):
                raw['contribution'] = '\n'.join(r.description)
                raw.pop('topic', None); raw.pop('tasks', None)
            original_level = str(r.details.get('award', r.details.get('level', '')))
            if r.level != original_level or not r.source_section and r.level:
                if 'level' in raw and 'award' not in raw:
                    raw['level'] = r.level
                else:
                    raw['award'] = r.level
            key = 'independent_outcomes' if r.source_key.startswith('outcome:') or not r.source_section and r.category in ('publication', 'competition', 'honor') else 'projects'
            data[section][key].append(raw)
            data[section]['status'] = '有相关经历或成果'
        r.details = deepcopy(raw)
    data['background'].update(entry_year=basic.entry_year, qualification=basic.qualification)
    data['application']['progress'] = basic.application_progress
    return StudentProfile.model_validate(data)
