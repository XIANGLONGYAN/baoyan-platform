from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Kind = Literal['xhs', 'notice']


SourceKind = Literal['xhs', 'notice', 'wechat', 'zhihu', 'official', 'message']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Capture(Input):
    kind: Kind
    task_id: str | None = Field(default=None, min_length=1, max_length=128)
    note_id: str | None = Field(default=None, min_length=1, max_length=128)
    notice_id: UUID | None = None
    source_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def source(self):
        if self.kind == 'xhs':
            if not self.task_id or not self.note_id or self.notice_id or self.source_revision:
                raise ValueError('小红书来源需任务和笔记编号')
        elif not self.notice_id or not self.source_revision or self.task_id or self.note_id:
            raise ValueError('官方通知需编号和明确版本')
        return self


class CaptureWrite(Capture):
    folder_id: UUID | None = None


class Snapshot(Input):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)
    kind: SourceKind
    key: str
    title: str
    url: str
    origin_path: str
    fetched_at: str
    text: str
    preview: str = ''
    text_truncated: bool = False
    source_revision: int | None = None
    queries: list[str] = Field(default_factory=list)
    image_count: int = 0
    warnings: list[str] = Field(default_factory=list)
    sha256: str


class Edit(Input):
    expected_revision: int = Field(ge=1)
    active: bool = True
    tags: list[str] = Field(default_factory=list, max_length=12)
    note: str = Field(default='', max_length=6000)

    @field_validator('tags')
    @classmethod
    def clean_tags(cls, value):
        result = list(dict.fromkeys(t.strip() for t in value if t.strip()))
        if any(len(t) > 40 for t in result):
            raise ValueError('标签最多40字')
        return result


class Entry(Input):
    id: UUID
    revision: int
    active: bool
    tags: list[str]
    note: str
    created_at: str
    updated_at: str
    kind: SourceKind
    source_key: str
    title: str
    url: str
    origin_path: str
    fetched_at: str
    snapshot_sha256: str
    excerpt: str


class Item(Entry):
    snapshot: Snapshot


class Page(Input):
    items: list[Entry]
    total: int
    offset: int
    limit: int
    tags: list[str]


class SourceHit(Input):
    capture: Capture
    title: str
    excerpt: str
    fetched_at: str
    origin_path: str
    saved_id: UUID | None = None


class SourcePage(Input):
    items: list[SourceHit]
    total: int
    offset: int
    limit: int


class Selection(Input):
    id: UUID
    snapshot_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')


class Summarize(Input):
    request_id: UUID
    title: str = Field(min_length=1, max_length=160)
    question: str = Field(min_length=1, max_length=2000)
    items: list[Selection] = Field(min_length=1, max_length=12)

    @model_validator(mode='after')
    def unique(self):
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError('所选来源不能重复')
        return self


class Paragraph(Input):
    text: str = Field(min_length=1, max_length=2200)
    source_id: str = Field(min_length=1, max_length=50)
    quote: str = Field(min_length=1, max_length=600)


class SummaryResult(Input):
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=12)
    caveats: list[str] = Field(default_factory=list, max_length=12)


class Summary(Input):
    id: UUID
    title: str
    question: str
    status: Literal['running', 'succeeded', 'failed', 'interrupted']
    created_at: str
    sources: list[Snapshot]
    source_ids: list[str]
    result: SummaryResult | None = None
    error: str | None = None
    model_requests: int = 0
    total_tokens: int = 0
    material_file_id: UUID | None = None
