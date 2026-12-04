"""The presentation schema is separate from legacy text presentations and resumes."""
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, AfterValidator, field_validator, model_validator

def _template(value):
    from ..templates.registry import validate_ppt
    return validate_ppt(value)

TemplateId = Annotated[str, AfterValidator(_template)]
TEMPLATES = {'ppt-classic': '经典学术', 'ppt-modern': '现代简约'}
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Bullet = Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)]
SlideId = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9_-]{1,64}$')]


class Model(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SlideText(Model):
    layout: Literal['cover', 'agenda', 'section', 'bullets', 'two_column', 'timeline', 'closing'] = 'bullets'
    title: Line = ''
    bullets: list[Bullet] = Field(default_factory=list, max_length=8)
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] = ''

    @field_validator('title')
    @classmethod
    def single_title(cls, value):
        return ' '.join(value.split())

    @field_validator('bullets')
    @classmethod
    def single_bullets(cls, values):
        return [' '.join(value.split()) for value in values]


class Slide(SlideText):
    id: SlideId = Field(default_factory=lambda: uuid4().hex)


class PptContent(Model):
    slides: list[Slide] = Field(min_length=1, max_length=24)

    @model_validator(mode='after')
    def bounded(self):
        if len({s.id for s in self.slides}) != len(self.slides):
            raise ValueError('PPT_DUPLICATE_SLIDE_ID')
        if sum(len(s.title) + len(s.notes) + sum(map(len, s.bullets)) for s in self.slides) > 36000:
            raise ValueError('PPT_CONTENT_TOO_LARGE')
        return self


def skeleton():
    return PptContent(slides=[Slide(layout='cover', title='自我介绍')])


def to_text(content):
    return '\n\n'.join('\n'.join([f'# {s.title}', *('- ' + b for b in s.bullets), s.notes]) for s in content.slides)


class PptCreate(Model):
    request_id: UUID
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = 'PPT'
    template: TemplateId = 'ppt-classic'
    content: PptContent | None = None
    application_id: UUID | None = None
    item_id: UUID | None = None


class PptGenerate(PptCreate):
    purpose: Literal['面试自我介绍', '科研汇报', '其他'] = '面试自我介绍'
    duration: Literal[3, 5, 8] = 5
    requirements: str = Field(default='', max_length=12000)


class PptSave(Model):
    expected_revision: int = Field(ge=1)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    template: TemplateId
    content: PptContent


class PptRender(Model):
    content: PptContent
    template: TemplateId = 'ppt-classic'
    page: int = Field(default=1, ge=1, le=24)
    width: int = Field(default=1280, ge=480, le=1600)


class PptRendered(Model):
    template: TemplateId
    page: int
    page_count: int
    width: int
    height: int
    image: str
    missing_glyphs: list[str]


class PptRevise(Model):
    request_id: UUID
    document_id: UUID
    content: PptContent
    slide_id: SlideId
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class PptAssisted(Model):
    slide: Slide
    missing_information: list[str] = Field(default_factory=list, max_length=25)


class GeneratedSlides(Model):
    missing_information: list[str] = Field(default_factory=list, max_length=25)
    slides: list[SlideText] = Field(min_length=1, max_length=24)
