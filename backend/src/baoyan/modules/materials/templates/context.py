"""ResumeContent → the docxtpl context every Word resume template uses. See CONTRACT.md §3."""
from ..resume.model import ROW_KINDS, ResumeContent, contact_items, dates, is_empty, pair_text, section_title

EN_TITLES = {'education': 'Education', 'research': 'Research Experience', 'projects': 'Projects',
             'publications': 'Publications', 'awards': 'Honors & Awards', 'skills': 'Skills', 'custom': 'Other'}


def resume_context(content: ResumeContent, language: str = 'zh') -> dict:
    b = content.basics
    sections = []
    for section in content.sections:
        entries = []
        for entry in section.entries:
            if is_empty(entry):
                continue
            pairs = [p for p in entry.pairs if p.label or p.value]
            entries.append({
                'title': entry.title, 'subtitle': entry.subtitle, 'meta': entry.meta,
                'start': entry.start, 'end': entry.end, 'dates': dates(entry),
                'pairs': [{'label': p.label, 'value': p.value, 'text': pair_text(p)} for p in pairs],
                'bullets': [text for text in entry.bullets if text],
            })
        if not entries:
            continue
        title = section.title or (EN_TITLES[section.kind] if language == 'en' else section_title(section))
        sections.append({'kind': section.kind, 'title': title, 'row': section.kind in ROW_KINDS, 'entries': entries})
    contacts = contact_items(b)
    if language == 'en' and b.intent:
        contacts = [item if item != '意向：' + b.intent else 'Objective: ' + b.intent for item in contacts]
    return {'name': b.name, 'phone': b.phone, 'email': b.email, 'intent': b.intent, 'contacts': contacts,
            'extra_lines': [line for line in b.extra_lines if line], 'has_photo': False, 'photo': None,
            'sections': sections, 'language': language}
