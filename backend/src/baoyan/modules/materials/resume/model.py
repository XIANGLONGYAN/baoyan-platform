"""Structured resume content: one model for every template, the editor and the derived text body."""
import re
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

# Import validators lazily to keep registry/context imports acyclic.
def _template(value):
    from ..templates.registry import validate_resume
    return validate_resume(value)

TemplateId = Annotated[str, AfterValidator(_template)]
SectionKind = Literal['education', 'research', 'projects', 'publications', 'awards', 'skills', 'custom']
TEMPLATE_NAMES = {'classic': '经典学术', 'modern': '现代简约'}
SECTION_TITLES = {'education': '教育背景', 'research': '科研经历', 'projects': '项目与实践',
                  'publications': '论文与成果', 'awards': '获奖', 'skills': '技能', 'custom': '其他'}
# Single-line items with a date (papers, awards); every other kind is a titled block with bullets.
ROW_KINDS = {'publications', 'awards'}
MAX_TEXT = 20000
MAX_ENTRIES = 80

_CONTROL = re.compile(r'[\x00-\x1f\x7f\u2028\u2029]+')
_INVISIBLE = re.compile(r'[\u200b-\u200d\u2060\ufeff]')


def clean_line(value: str) -> str:
    """Every field is one line: line breaks and control characters become spaces."""
    return _CONTROL.sub(' ', _INVISIBLE.sub('', value)).replace('\u00a0', ' ').strip()


def Line(limit):
    return Annotated[str, StringConstraints(max_length=limit), AfterValidator(clean_line)]


Id = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9_-]{1,40}$')]


def new_id():
    return uuid4().hex[:12]


class Model(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Basics(Model):
    name: Line(40) = ''
    phone: Line(40) = ''
    email: Line(120) = ''
    intent: Line(120) = ''
    extra_lines: list[Line(120)] = Field(default_factory=list, max_length=3)


class Pair(Model):
    label: Line(20) = ''
    value: Line(500) = ''


class Entry(Model):
    id: Id
    title: Line(200) = ''
    subtitle: Line(200) = ''
    meta: Line(300) = ''
    start: Line(20) = ''
    end: Line(20) = ''
    bullets: list[Line(500)] = Field(default_factory=list, max_length=10)
    pairs: list[Pair] = Field(default_factory=list, max_length=12)


class Section(Model):
    id: Id
    kind: SectionKind
    title: Line(30) = ''
    entries: list[Entry] = Field(default_factory=list, max_length=30)


class ResumeContent(Model):
    basics: Basics = Field(default_factory=Basics)
    sections: list[Section] = Field(default_factory=list, max_length=12)

    @model_validator(mode='after')
    def bounded(self):
        ids = [s.id for s in self.sections] + [e.id for s in self.sections for e in s.entries]
        if len(ids) != len(set(ids)):
            raise ValueError('分节与条目的id不能重复')
        if sum(len(s.entries) for s in self.sections) > MAX_ENTRIES:
            raise ValueError(f'条目总数不能超过{MAX_ENTRIES}')
        if text_length(self) > MAX_TEXT:
            raise ValueError(f'简历文字总数不能超过{MAX_TEXT}')
        return self


def text_length(content: ResumeContent) -> int:
    b = content.basics
    total = sum(map(len, (b.name, b.phone, b.email, b.intent, *b.extra_lines)))
    for section in content.sections:
        total += len(section.title)
        for e in section.entries:
            total += sum(map(len, (e.title, e.subtitle, e.meta, e.start, e.end, *e.bullets)))
            total += sum(len(p.label) + len(p.value) for p in e.pairs)
    return total


def strings(content: ResumeContent):
    """Every text field of a resume."""
    b = content.basics
    yield from (b.name, b.phone, b.email, b.intent, *b.extra_lines)
    for section in content.sections:
        yield section.title
        for e in section.entries:
            yield from (e.title, e.subtitle, e.meta, e.start, e.end, *e.bullets)
            for p in e.pairs:
                yield from (p.label, p.value)


def section_title(section: Section) -> str:
    return section.title or SECTION_TITLES[section.kind]


def dates(entry: Entry) -> str:
    return ' – '.join(v for v in (entry.start, entry.end) if v)


def contact_items(basics: Basics) -> list[str]:
    return [v for v in (basics.phone, basics.email, '意向：' + basics.intent if basics.intent else '') if v]


def is_empty(entry: Entry) -> bool:
    return not (entry.title or entry.subtitle or entry.meta or entry.start or entry.end
                or any(entry.bullets) or any(p.label or p.value for p in entry.pairs))


def pair_text(pair: Pair) -> str:
    return f'{pair.label}：{pair.value}' if pair.label and pair.value else pair.label or pair.value


def to_markdown(content: ResumeContent) -> str:
    """Derived text body kept next to structured content, so text-based features keep working."""
    b = content.basics
    lines = ['# ' + b.name] if b.name else []
    if contact := contact_items(b):
        lines.append(' | '.join(contact))
    lines += [v for v in b.extra_lines if v]
    for section in content.sections:
        lines += ['', '## ' + section_title(section)]
        for entry in section.entries:
            if is_empty(entry):
                continue
            when = dates(entry)
            details = [entry.meta] + [pair_text(p) for p in entry.pairs] + entry.bullets
            if section.kind in ROW_KINDS:
                head = '　'.join(v for v in (entry.title, entry.subtitle) if v)
                lines.append('- ' + head + (f'（{when}）' if when else ''))
                lines += ['  - ' + v for v in details if v]
            elif section.kind == 'skills' and not entry.subtitle and not when:
                if entry.title:
                    lines.append('### ' + entry.title)
                lines += ['- ' + v for v in details if v]
            else:
                if entry.title:
                    lines += ['', '### ' + entry.title]
                if line := ' · '.join(v for v in (entry.subtitle, when) if v):
                    lines.append(line)
                if entry.meta:
                    lines.append(entry.meta)
                lines += [pair_text(p) for p in entry.pairs if p.label or p.value]
                lines += ['- ' + v for v in entry.bullets if v]
    return '\n'.join(lines).strip() + '\n' if lines else ''


def skeleton() -> ResumeContent:
    """Empty resume: the usual sections without entries."""
    return ResumeContent(sections=[Section(id=new_id(), kind=kind, title=SECTION_TITLES[kind])
                                   for kind in ('education', 'research', 'projects', 'awards', 'skills')])


def sample(template: str = 'modern') -> ResumeContent:
    """Fictional 【示例】 resume used by the template previews; identical to the approved mockups.

    The 经典学术 mockup has no line under the name, so its sample leaves `extra_lines` empty.
    """
    def entry(key, title, subtitle='', start='', end='', meta='', bullets=(), pairs=()):
        return dict(id=key, title=title, subtitle=subtitle, start=start, end=end, meta=meta,
                    bullets=list(bullets), pairs=[dict(label=a, value=b) for a, b in pairs])
    return ResumeContent.model_validate(dict(
        basics=dict(name='林知远', phone='138-0000-0000', email='lin.zhiyuan@example.com',
                    intent='新闻传播学 学术型硕士', extra_lines=[] if template == 'classic' else ['新闻传播学　本科　2023 级']),
        sections=[
            dict(id='education', kind='education', title='教育背景', entries=[
                entry('edu-1', '【示例】华东某大学', '新闻与传播学院　新闻传播学（本科）', '2023.09', '2027.06',
                      '均分 89.6 / 100　专业排名 3 / 86（前 4%）',
                      pairs=[('主修课程', '传播学理论（95）、传播研究方法（94）、新闻采访与写作（93）、社会统计学（92）')])]),
            dict(id='research', kind='research', title='科研经历', entries=[
                entry('res-1', '短视频平台中的公共议题传播', '国家级大学生创新训练项目　核心成员', '2025.03', '至今', bullets=[
                    '负责访谈提纲设计，完成 20 份深度访谈的转录与 NVivo 编码，提炼出 3 类议题扩散路径',
                    '设计并发放问卷，回收有效问卷 412 份；用 Python 独立完成数据清洗与描述统计',
                    '执笔研究报告“议题框架”一章（约 8000 字），项目中期检查获评“优秀”']),
                entry('res-2', '县级融媒体中心的用户参与机制', '学院教师课题　研究助理', '2024.09', '2025.01', bullets=[
                    '系统梳理国内外相关文献 60 余篇，完成文献综述初稿并在课题组例会汇报',
                    '随课题组赴 2 家县级融媒体中心实地调研，整理访谈记录约 5 万字'])]),
            dict(id='projects', kind='projects', title='项目与实践', entries=[
                entry('pro-1', '某市融媒体中心', '新媒体编辑（实习）', '2024.07', '2024.09', bullets=[
                    '负责微信公众号日常选题与编辑，独立撰写推文 18 篇，单篇最高阅读 6.2 万',
                    '参与“城市更新”系列短视频策划，承担 4 期脚本撰写与字幕校对']),
                entry('pro-2', '校报融媒体中心', '副主编', '2023.10', '2025.06', bullets=[
                    '带领 12 人编辑团队，策划并完成校园专题报道 9 期',
                    '推动建立选题会与三审流程，公众号推文平均阅读量提升约 40%'])]),
            dict(id='publications', kind='publications', title='论文与成果', entries=[
                entry('pub-1', '课程论文《地方媒体融合转型中的编辑角色》，获学院优秀课程论文', start='2024.12'),
                entry('pub-2', '《短视频评论区公共讨论的质量评估》（第二作者），入选校级学术年会分论坛报告', start='2025.11')]),
            dict(id='awards', kind='awards', title='获奖', entries=[
                entry('awd-1', '全国大学生广告艺术大赛', '省级二等奖', '2024.06'),
                entry('awd-2', '校级学业奖学金 ×2（一等、二等）', start='2024 / 2025'),
                entry('awd-3', '校级优秀学生干部', start='2025.05')]),
            dict(id='skills', kind='skills', title='技能', entries=[
                entry('skl-1', '', pairs=[
                    ('研究方法', 'NVivo 质性编码、问卷设计、Python 数据清洗（pandas）、SPSS 描述统计与回归'),
                    ('软件', 'Adobe Photoshop、Premiere、InDesign'),
                    ('英语', 'IELTS 7.0（听 7.5　读 7.5　写 6.5　说 6.5）；CET-6 612')])]),
        ]))
