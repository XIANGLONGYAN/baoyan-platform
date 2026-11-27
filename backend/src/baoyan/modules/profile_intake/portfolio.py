"""Versioned facts. Legacy student_profile is a projection, never a second editable copy."""
from __future__ import annotations

from copy import deepcopy
from datetime import date
import re
from typing import Literal
from uuid import UUID, NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .schemas import Background, Contact, StudentProfile

from .schemas import Basic, ResumeRecord, CATEGORIES

FACT_SECTIONS = ('background', 'english', 'experience', 'skills')


def category_for(value):
    text = str(value)
    for words, category in [(('奖学金', '荣誉'), 'honor'), (('竞赛', '获奖'), 'competition'), (('论文', '专利', '成果'), 'publication'),
                            (('实习',), 'internship'), (('学生工作', '社团'), 'student_work'), (('科研', '研究'), 'research')]:
        if any(word in text for word in words):
            return category
    return 'project'


def months(value):
    found = re.findall(r'((?:19|20)\d{2})[年./-](0?[1-9]|1[0-2])(?:月|(?=\D|$))', str(value or ''))
    return [f'{year}-{int(month):02d}' for year, month in found]


def from_student(student, original, previous_basic=None, previous_records=(), changed=None):
    """Replace only changed questionnaire blocks; stable slots avoid duplicate imports on retries."""
    data = student.model_dump(mode='json')
    basic = (previous_basic or Basic()).model_copy(deep=True)
    contact = (original or {}).get('contact', {})
    if isinstance(contact, dict):
        for k in ('name', 'phone', 'email'):
            if k in contact:
                setattr(basic, k, contact[k] or '')
    basic.entry_year = student.background.entry_year
    basic.qualification = student.background.qualification
    basic.application_progress = student.application.progress
    changed = set(FACT_SECTIONS if changed is None else changed)
    records = [r.model_copy(deep=True) for r in previous_records if (r.source_section or section_for(r)) not in changed]
    prior = {(r.source_section, r.source_key): r for r in previous_records}

    def add(section, key, category, name, raw, **kwargs):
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
                desc = [str(item[k]) for k in ('topic', 'contribution') if item.get(k)] + [str(x) for x in item.get('tasks', [])]
                period = months(item.get('period', item.get('date', '')))
                add('experience', f'{prefix}:{index}', category_for(item.get('types', item.get('type', ''))), item.get('name'), item,
                    role=str(item.get('role', item.get('authorship', ''))), organization=str(item.get('organization', item.get('venue', ''))),
                    description=desc[:40], level=str(item.get('award', item.get('level', ''))),
                    start_month=period[0] if period and prefix == 'project' else '',
                    end_month=period[-1] if period and (len(period) > 1 or prefix == 'outcome') else '')
    if 'skills' in changed and data['skills'] != StudentProfile().model_dump()['skills']:
        add('skills', 'section', 'skill', '技能', data['skills'], description=[data['skills']['notes']] if data['skills'].get('notes') else [])
    return Basic.model_validate(basic.model_dump()), records


def section_for(record):
    return {'education': 'background', 'language': 'english', 'skill': 'skills'}.get(record.category, 'experience')


def project(student, basic, records):
    """Project canonical entries to the unchanged questionnaire/Node contract."""
    data = student.model_dump(mode='json')
    empty = StudentProfile().model_dump(mode='json')
    for section in FACT_SECTIONS:
        data[section] = deepcopy(empty[section])
    for r in records:
        section = r.source_section or section_for(r)
        raw = deepcopy(r.details)
        if r.source_key == 'section':
            if section == 'background':
                raw['school'] = r.organization or r.name
                if r.description:
                    raw['major'] = r.description[0]
            elif section == 'experience':
                raw['manual_story'] = '\n'.join(r.description)
            elif section in ('skills', 'english'):
                raw['notes'] = '\n'.join(r.description)
            data[section].update(raw)
        elif section == 'background':
            data[section].update(raw)
            data[section]['school'] = r.organization or r.name
            if r.description:
                data[section]['major'] = r.description[0]
        elif section == 'english':
            if r.level or 'score' in raw:
                raw['score'] = r.level
            data[section].setdefault('exams', {})[r.name] = raw
            if not data[section]['languages'] and not r.source_section:
                data[section]['languages'] = ['英语'] if re.search('英语|六级|四级|雅思|托福|CET|IELTS|TOEFL', r.name, re.I) else [r.name]
        elif section == 'skills':
            data[section]['notes'] = '\n'.join(filter(None, [data[section]['notes'], r.name, *r.description]))
        else:
            raw['name'] = r.name
            for key, value in [('role', r.role), ('organization', r.organization)]:
                if value or key in raw:
                    raw[key] = value
            old_months = months(raw.get('period', raw.get('date', '')))
            original_months = ([old_months[0], old_months[-1] if len(old_months) > 1 else ''] if not r.source_key.startswith('outcome:') else ['', old_months[-1]]) if old_months else ['', '']
            if [r.start_month, r.end_month] != original_months:
                raw['period'] = ' – '.join([r.start_month, r.end_month])
            if r.description:
                # Preserve the original structured contribution/tasks unless a user edited the points.
                original = [str(r.details[k]) for k in ('topic', 'contribution') if r.details.get(k)] + [str(x) for x in r.details.get('tasks', [])]
                if r.description != original:
                    raw['contribution'] = '\n'.join(r.description)
                    raw.pop('topic', None); raw.pop('tasks', None)
            if r.level:
                raw['award'] = r.level
            key = 'independent_outcomes' if r.source_key.startswith('outcome:') or r.category in ('publication', 'competition', 'honor') else 'projects'
            data[section][key].append(raw)
            data[section]['status'] = '有相关经历或成果'
    data['background'].update(entry_year=basic.entry_year, qualification=basic.qualification)
    data['application']['progress'] = basic.application_progress
    return StudentProfile.model_validate(data)
