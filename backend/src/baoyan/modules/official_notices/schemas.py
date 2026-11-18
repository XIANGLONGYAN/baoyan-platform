from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator
from ..profile_intake.context import Evidence

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Phase = Literal['summer_camp', 'pre_admission', 'september', 'general', 'other']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Criteria(Input):
    schools: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]] = Field(default_factory=list, max_length=6)
    topic: str = Field(default='', max_length=200)
    entry_year: int = Field(ge=2000, le=2100)
    profile_revision: int | None = Field(default=None, ge=1)
    max_searches: int = Field(default=2, ge=1, le=6)
    max_pages: int = Field(default=4, ge=1, le=8)
    source_urls: list[Annotated[str, StringConstraints(max_length=2000)]] = Field(default_factory=list, max_length=4)

    @field_validator('source_urls')
    @classmethod
    def official_sources(cls, values):
        from baoyan.web_sources import official_url
        domains = ('edu.cn','ac.cn','cas.cn','gov.cn','chsi.com.cn')
        result = [official_url(value, domains) for value in values]
        if any(value is None for value in result): raise ValueError('仅支持公开官方域名链接')
        return list(dict.fromkeys(result))


class Start(Input):
    request_id: UUID
    criteria: Criteria


class Extracted(Input):
    title: Text
    school: Text
    department: str = Field(max_length=300)
    phase: Phase
    identity_evidence: list[Text] = Field(min_length=1, max_length=4)
    entry_year: int | None = Field(ge=2000, le=2100)
    year_quote: Text | None
    published_on: date | None
    published_quote: Text | None
    deadline_date: date | None
    deadline_time: str | None = Field(pattern=r'^\d{2}:\d{2}(:\d{2})?$')
    deadline_quote: Text | None
    requirements: list[Text] = Field(max_length=8)
    summary: str = Field(max_length=2000)
    fit_note: str = Field(max_length=2000)
    profile_fact_ids: list[str] = Field(max_length=30)


class PageExtraction(Input):
    notice: Extracted | None
    follow_refs: list[str] = Field(max_length=8)


class Source(Input):
    url: str
    title: str
    fetched_at: str
    sha256: str
    text_truncated: bool


class SourceSnapshot(Source):
    text: str


class Notice(Input):
    id: UUID
    revision: int
    created_at: str
    last_seen_at: str
    data: Extracted
    source: Source
    warnings: list[str]
    changed_fields: list[str]
    matched_facts: list[Evidence]
    unread: bool
    profile_revision: int | None
    imported_project: UUID | None = None


class NoticePage(Input):
    items: list[Notice]
    total: int
    offset: int
    limit: int


class Job(Input):
    id: UUID
    request: Start
    status: Literal['queued', 'running', 'succeeded', 'partial', 'failed', 'interrupted', 'cancelled']
    stage: str
    created_at: str
    updated_at: str
    notice_ids: list[UUID]
    source_count: int
    usage: dict[str, int]
    trace: list[dict]
    warnings: list[str]
    error: str | None
    cancel_requested: bool
    can_resume: bool
    watch_id: UUID | None


class WatchWrite(Input):
    request_id: UUID
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    criteria: Criteria
    interval_hours: Literal[6, 12, 24, 72, 168] = 24
    enabled: bool = False


class WatchEdit(WatchWrite):
    expected_revision: int = Field(ge=1)


class Watch(Input):
    id: UUID
    revision: int
    name: str
    criteria: Criteria
    interval_hours: int
    enabled: bool
    next_run_at: str
    last_job_id: UUID | None
    last_error: str | None


class Adopt(Input):
    request_id: UUID
    notice_revision: int = Field(ge=1)
    confirmed: Literal[True]
    school: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    department: str = Field(default='', max_length=160)
    program: str = Field(default='', max_length=160)
    deadline: AwareDatetime | None = None
    profile_revision: int | None = Field(default=None, ge=1)


class Capabilities(Input):
    ready: bool
    domains: list[str]
    note: str = '有限官方域名检索；日期与匹配为带原文依据的提取建议，转为申请前需本人核对。订阅默认关闭。'
