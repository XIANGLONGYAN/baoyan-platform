from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from ..discovery import CandidateRead, Source
from ...profile_intake.context import Evidence
from baoyan.web_sources import official_url


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Preferences(Input):
    note: str = Field(default='', max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=12)
    priority: int = Field(default=0, ge=0, le=5, strict=True)
    position: int = Field(default=0, ge=0, le=9999, strict=True)
    archived: bool = False

    @field_validator('tags')
    @classmethod
    def clean_tags(cls, values):
        values = [v.strip() for v in values]
        if any(not v or len(v) > 30 for v in values):
            raise ValueError('标签须为1至30字')
        if len(set(values)) != len(values):
            raise ValueError('标签不可重复')
        return values


class ManualTarget(Input):
    name: str = Field(min_length=1, max_length=80)
    school: str = Field(min_length=1, max_length=150)
    department: str = Field(default='', max_length=150)
    homepage: str = Field(default='', max_length=2000)
    research: str = Field(default='', max_length=2000)

    @field_validator('homepage')
    @classmethod
    def public_homepage(cls, value):
        if not value:
            return ''
        url = official_url(value)
        if not url:
            raise ValueError('请填写高校或科研院所公开主页；其他线索可记在私人备注中')
        return url


class Create(Input):
    request_id: UUID
    discovery_id: UUID | None = None
    candidate_index: int | None = Field(default=None, ge=0, le=5)
    library_id: str | None = Field(default=None, min_length=1, max_length=150)
    dataset_version: str | None = Field(default=None, min_length=1, max_length=80)
    manual: ManualTarget | None = None
    preferences: Preferences = Field(default_factory=Preferences)

    @model_validator(mode='after')
    def target(self):
        discovered = self.discovery_id is not None and self.candidate_index is not None
        incomplete_discovery = (self.discovery_id is None) != (self.candidate_index is None)
        incomplete_library = (self.library_id is None) != (self.dataset_version is None)
        origins = sum([discovered, self.manual is not None, self.library_id is not None])
        if incomplete_discovery or incomplete_library or origins != 1:
            raise ValueError('请选择一个联网候选、库内导师或手工目标；库内导师须指定数据版本')
        return self


class Edit(Input):
    request_id: UUID
    expected_revision: int = Field(ge=1, strict=True)
    preferences: Preferences


class Intent(Input):
    id: UUID
    revision: int
    created_at: str
    updated_at: str
    origin: Literal['discovery', 'manual', 'library']
    library_id: str | None = None
    dataset_version: str | None = None
    discovery_id: UUID | None = None
    candidate_index: int | None = None
    profile_revision: int | None = None
    profile_hash: str | None = None
    target: CandidateRead
    homepage: str = ''
    profile_facts: list[Evidence] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    preferences: Preferences


class IntentPage(Input):
    items: list[Intent]
    total: int
    active: int
    archived: int


class Link(Input):
    id: str
    title: str
    revision: int | None = None
    status: str = ''


class Related(Input):
    preparations: list[Link]
    materials: list[Link]
    applications: list[Link]


class Prepare(Input):
    request_id: UUID
    max_searches: int = Field(default=2, ge=0, le=2, strict=True)
    max_pages: int = Field(default=4, ge=1, le=4, strict=True)


class Export(Input):
    ids: list[UUID] = Field(min_length=1, max_length=1000)
    format: Literal['json', 'csv'] = 'json'


class CoverageSchool(Input):
    school: str
    saved_targets: int
    manual_targets: int
    source_pages: int
    last_fetched_at: str | None = None


class Coverage(Input):
    scope: Literal['private_saved_evidence'] = 'private_saved_evidence'
    schools: list[CoverageSchool]
    saved_targets: int
    source_pages: int
    note: str = '仅统计本账号已保存的意向及来源；不代表院校全量师资、身份已核验或当年招生覆盖。未启动批量采集。'
