"""Request and response bodies of the structured resume endpoints."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from .model import Basics, Line, Model, Pair, ResumeContent, SectionKind, TemplateId

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TemplateRead(Model):
    id: TemplateId
    name: str
    kind: Literal['resume'] = 'resume'


class RenderWrite(Model):
    """Unsaved content, rendered as the editor types."""
    content: ResumeContent
    template: TemplateId = 'classic'
    page: int = Field(1, ge=1, le=80)
    width: int = Field(1240, ge=480, le=1600)


class RenderRead(Model):
    template: TemplateId
    page: int
    page_count: int
    width: int
    height: int
    image: str  # data:image/png;base64,...
    missing_glyphs: list[str]


class ResumeCreate(Model):
    request_id: UUID
    title: Title = '简历'
    template: TemplateId = 'classic'
    content: ResumeContent | None = None  # None: empty skeleton of the usual sections
    source_file_id: UUID | None = None  # content was extracted from this file and confirmed by the user


class ResumeSave(Model):
    expected_revision: int = Field(ge=1)
    title: Title
    template: TemplateId
    content: ResumeContent
    reviewed: bool = False


class ProfileDraftWrite(Model):
    request_id: UUID
    template: TemplateId = 'classic'
    title: Title | None = None


class ExtractWrite(Model):
    request_id: UUID
    file_id: UUID


class ExtractRead(Model):
    file_id: UUID
    filename: str
    sha256: str
    content: ResumeContent
    missing_information: list[str]
    model: str
    usage: dict[str, int] = Field(default_factory=dict)


# Model outputs. Ids are assigned by the server, never by the model.
class BulletItem(Model):
    index: int = Field(ge=0, le=60)
    bullets: list[Annotated[str, StringConstraints(max_length=500)]] = Field(max_length=4)


class BulletResult(Model):
    items: list[BulletItem] = Field(max_length=60)
    missing_information: list[Annotated[str, StringConstraints(max_length=300)]] = Field(default_factory=list, max_length=25)


class ExtractedEntry(Model):
    title: Line(200) = ''
    subtitle: Line(200) = ''
    meta: Line(300) = ''
    start: Line(20) = ''
    end: Line(20) = ''
    bullets: list[Line(500)] = Field(default_factory=list, max_length=10)
    pairs: list[Pair] = Field(default_factory=list, max_length=12)


class ExtractedSection(Model):
    kind: SectionKind
    title: Line(30) = ''
    entries: list[ExtractedEntry] = Field(default_factory=list, max_length=30)


class Extracted(Model):
    basics: Basics = Field(default_factory=Basics)
    sections: list[ExtractedSection] = Field(default_factory=list, max_length=12)
    missing_information: list[Annotated[str, StringConstraints(max_length=300)]] = Field(default_factory=list, max_length=25)
