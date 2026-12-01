"""Shared meanings of confirmed profile leaves; preference is not acquired skill."""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict

class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    source: str
    text: str
    confirmed: bool
    field_path: str | None = None
    role: Literal['unspecified', 'self_report', 'preference', 'target_time', 'eligibility_status', 'task_requirements', 'attachment', 'mentor_research'] = 'unspecified'


SECTIONS = {'application': '申请进度', 'path': '培养路径意向', 'goal': '本轮目标', 'background': '本科背景',
            'english': '外语自述', 'experience': '本人经历', 'skills': '本人技能自述', 'interests': '未来研究兴趣',
            'methods': '研究方法意向', 'transition': '跨方向意向', 'career': '职业意向', 'priorities': '选择偏好',
            'guidance': '指导偏好', 'location': '地区偏好', 'strategy': '申请策略', 'constraints': '本人限制条件',
            'materials': '材料提供意愿', 'supplement': '补充自述'}
PREFERENCES = {'path', 'goal', 'interests', 'methods', 'transition', 'career', 'priorities', 'guidance', 'location', 'strategy', 'constraints', 'materials'}
LABELS = {'school': '本科院校', 'major': '本科专业', 'rank': '本人排名', 'cohort': '排名总人数', 'grade_value': '成绩',
          'grade_scale': '计分制', 'progress': '申请进展', 'accepted_paths': '可接受培养路径', 'primary': '首选',
          'status': '填写状态', 'manual_story': '本人贡献自述', 'projects': '代表项目', 'contribution': '本人贡献',
          'outcomes': '成果', 'notes': '补充说明', 'accepted_methods': '可接受研究方法', 'custom_topic': '未来兴趣主题',
          'accepted_topics': '可接受方向', 'preferred_regions': '地区意向'}


def field_context(path):
    relative = path.removeprefix('student_profile.')
    if relative == 'background.entry_year':
        return '拟申请研究生入学年份（不是本科入学年份）', 'target_time'
    if relative == 'background.qualification':
        return '推免资格状态（不是学历或学位）', 'eligibility_status'
    parts = re.sub(r'\[\d+\]', '', relative).split('.')
    section = parts[0]
    source = SECTIONS.get(section, '本人提供信息') + ' / ' + LABELS.get(parts[-1], '已填写内容')
    return source, 'preference' if section in PREFERENCES else 'self_report'


SEMANTICS = ('字段语义必须保留：target_time是拟申请研究生入学年份，不是本科入学年份。'
             '该年份只能用于申请意向或拟入读研究生的计划，绝不能放到本科教育经历起止时间；未提供本科起止年份就保留待补充。'
             'eligibility_status仅是推免资格状态，不代表学历、学位或当前年级；尚未确认推免资格不能改写为学历尚未确认。'
             'preference是可接受、想学、愿意接触或未来目标，不是已经掌握的能力。尤其accepted_methods只表示可接受研究方法，不能写成已掌握或已受训练；'
             '已有能力和完成的贡献只能来自skills或experience的明确自述，且不能扩大掌握程度。'
             'self_report仍须保留原话的否定、未知与时态，不把拟开展事项写成已完成。'
             'task_requirements只是写作要求和目标线索，不是申请人已经做过的经历；其中的导师研究主题不得归给申请人。'
             'attachment是未确认原文，信息矛盾时待本人核对。'
             'mentor_research是导师与论文公开线索，不是申请人的经历或成果，不能归给申请人；不代表招生、资助或已阅读整篇论文。')


def profile_facts(profile):
    from .privacy import sanitize, private_values
    values = private_values(profile)
    facts = []
    def walk(value, path):
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, path + '.' + str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f'{path}[{index}]')
        elif value is not None and str(value).strip():
            source, role = field_context(path)
            facts.append(Evidence(id='P' + str(len(facts) + 1), source=source, text=str(value), confirmed=True, field_path=path, role=role))
    walk(sanitize(profile.student_profile.model_dump(mode='json'), values), 'student_profile')
    if isinstance(profile.original_profile, dict) and isinstance(profile.original_profile.get('contact'), dict):
        # Phone and email never reach a model; the name is the only contact fact.
        walk(sanitize({'name': profile.original_profile['contact'].get('name')}, values), 'contact')
    if profile.basic:
        walk({'undergraduate_start': profile.basic.undergraduate_start, 'undergraduate_end': profile.basic.undergraduate_end}, 'basic')
    for record in profile.resume_records or []:
        # One compact fact per canonical record also preserves facts that cannot fit the legacy schema
        # (e.g. a second education record), without exposing upload IDs or source bookkeeping.
        import json
        snapshot = record.model_dump(mode='json', exclude={'id', 'file_ids', 'featured', 'featured_order', 'source_section', 'source_key'})
        text = json.dumps(sanitize(snapshot, values), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        facts.append(Evidence(id='R' + record.id.hex, source='履历 / ' + sanitize(record.name, values), text=text, confirmed=True,
                              field_path='resume_records.' + str(record.id), role='self_report'))
    return facts
