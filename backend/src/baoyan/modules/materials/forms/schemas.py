from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Position(Model):
    table: int | None = None
    row: int | None = None
    column: int | None = None
    paragraph: int | None = None
    page: int | None = None
    pdf_field: str | None = None


class FormField(Model):
    id: str
    label: str
    position: Position
    kind: Literal['short', 'long', 'photo'] = 'short'
    manual: bool = False
    max_length: int = Field(6000, ge=1, le=6000)
    min_length: int = Field(0, ge=0, le=6000)
    limit_unit: Literal['characters', 'words'] = 'characters'
    profile_field: str | None = None
    value: str = ''
    source: Literal['profile', 'ai', 'missing'] = 'missing'
    # The exact placeholder is only used by the native writer, never as model instructions.
    placeholder: str | None = None
    options: list[str] = Field(default_factory=list)
    pdf_states: dict[str, str] = Field(default_factory=dict)


class PreviewCell(Model):
    text: str
    row: int
    column: int
    rowspan: int = 1
    colspan: int = 1
    field_id: str | None = None


class PreviewTable(Model):
    cells: list[PreviewCell]
    rows: int
    columns: int


class FormContent(Model):
    template_file_id: UUID
    format: Literal['docx', 'pdf']
    fields: list[FormField] = Field(max_length=200)
    tables: list[PreviewTable] = Field(default_factory=list)
    photo_file_id: UUID | None = None
    output_file_id: UUID | None = None
    application_id: UUID | None = None
    item_id: UUID | None = None


class AnalyzeWrite(Model):
    requirements: str = Field(default='', max_length=2000)
    request_id: UUID
    file_id: UUID
    application_id: UUID | None = None
    item_id: UUID | None = None


class FieldValue(Model):
    id: str
    value: str = Field(max_length=6000)


class FormSave(Model):
    request_id: UUID
    expected_revision: int = Field(ge=1)
    expected_profile_revision: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=200)
    values: list[FieldValue] = Field(max_length=200)
    photo_file_id: UUID | None = None
    ai_field_ids: list[str] = Field(default_factory=list, max_length=200)


class Mapping(Model):
    id: str
    profile_field: str | None = None
    long_text: bool = False


class Mappings(Model):
    items: list[Mapping] = Field(max_length=200)


class Draft(Model):
    id: str
    text: str = Field(max_length=6000)
    evidence_ids: list[str] = Field(max_length=100)


class Drafts(Model):
    items: list[Draft] = Field(max_length=200)


class FormRevise(Model):
    request_id: UUID
    document_id: UUID
    field_id: str = Field(min_length=1, max_length=200)
    value: str = Field(default='', max_length=6000)
    instruction: str = Field(min_length=1, max_length=1000)


class FormRevised(Model):
    value: str = Field(max_length=6000)
    summary: str = ''
    dropped: list[str] = Field(default_factory=list)
