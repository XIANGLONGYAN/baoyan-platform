from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from ..discovery import CandidateRead, Source, SourceSnapshot
from ...profile_intake.context import Evidence
from baoyan.web_sources import official_url


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class ResearchNote(Input):
    id: str = Field(default='', max_length=64, pattern=r'^(?:[A-Za-z0-9_-]{1,64})?$')
    kind: Literal['paper', 'project', 'training']
    text: str = Field(min_length=1, max_length=2000)
    source: str = Field(min_length=1, max_length=2000)
    period: str = Field(default='', max_length=100)


class PersonalInfo(Input):
    mentor_role: Literal['', '大导', '小导'] = ''
    related_senior_names: list[str] = Field(default_factory=list, max_length=30)
    related_junior_names: list[str] = Field(default_factory=list, max_length=30)

    @field_validator('related_senior_names', 'related_junior_names')
    @classmethod
    def mentor_names(cls, values):
        values = [v.strip() for v in values]
        if any(not v or len(v) > 100 for v in values) or len(set(values)) != len(values):
            raise ValueError('关联导师姓名须为1至100字，且不可重复')
        return values
    name: str = Field(default='', max_length=150)
    school: str = Field(default='', max_length=500)
    department: str = Field(default='', max_length=500)
    title: str = Field(default='', max_length=200)
    email: str = Field(default='', max_length=500)
    phone: str = Field(default='', max_length=500)
    homepage: str = Field(default='', max_length=2000)
    orcid: str = Field(default='', max_length=100)
    representative_doi: str = Field(default='', max_length=200)
    research: str = Field(default='', max_length=10000)
    research_notes: list[ResearchNote] = Field(default_factory=list, max_length=30)
    match_explanation: str = Field(default='', max_length=10000)
    contact_status: str = Field(default='', max_length=500)
    custom_fields: dict[str, str] = Field(default_factory=dict, max_length=30)

    @field_validator('homepage')
    @classmethod
    def homepage_link(cls, value):
        from urllib.parse import urlsplit
        if value:
            parsed = urlsplit(value)
            if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError('请填写有效的http或https主页链接')
        return value

    @field_validator('custom_fields')
    @classmethod
    def bounded_fields(cls, values):
        if any(not k.strip() or len(k) > 100 or len(v) > 4000 for k, v in values.items()):
            raise ValueError('自定义信息名称1至100字，内容最多4000字')
        return values


class Preferences(Input):
    personal_info: PersonalInfo = Field(default_factory=PersonalInfo)
    note: str = Field(default='', max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=12)
    priority: int = Field(default=0, ge=0, strict=True)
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
    orcid: str = Field(default='', max_length=100)
    representative_doi: str = Field(default='', max_length=200)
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
    candidate_index: int | None = Field(default=None, ge=0)
    manual: ManualTarget | None = None
    library_id: str | None = Field(default=None, min_length=1, max_length=200)
    dataset_version: str | None = Field(default=None, min_length=1, max_length=200)
    preferences: Preferences = Field(default_factory=Preferences)

    @model_validator(mode='after')
    def target(self):
        if self.library_id is not None or self.dataset_version is not None:
            if not self.library_id or not self.dataset_version or self.discovery_id is not None or self.candidate_index is not None or self.manual is not None:
                raise ValueError('收藏导师须指定导师编号和数据版本')
            return self
        discovered = self.discovery_id is not None and self.candidate_index is not None
        if (self.discovery_id is None) != (self.candidate_index is None) or discovered == (self.manual is not None):
            raise ValueError('请选择一个查找候选或手工目标')
        return self


class Edit(Input):
    request_id: UUID
    expected_revision: int = Field(ge=1, strict=True)
    preferences: Preferences


class HomepageRead(Input):
    expected_revision: int = Field(ge=1, strict=True)
    homepage: str = Field(default='', max_length=2000)
    custom_fields: list[str] = Field(default_factory=list, max_length=30)

    @field_validator('custom_fields')
    @classmethod
    def custom_names(cls, values):
        if any(not v.strip() or len(v) > 100 for v in values):
            raise ValueError('信息名称1至100字')
        return list(dict.fromkeys(v.strip() for v in values))


class HomepageDraft(Input):
    info: PersonalInfo
    source: SourceSnapshot
    from_snapshot: bool = False


class Reorder(Input):
    request_id: UUID
    ids: list[UUID] = Field(min_length=1, max_length=1000)
    revisions: dict[str, int] = Field(min_length=1, max_length=1000)


class SavedMatch(Input):
    discovery_id: UUID
    candidate_index: int
    match_question: str = ''
    profile_revision: int | None = None
    profile_hash: str | None = None
    target: CandidateRead
    profile_facts: list[Evidence] = Field(default_factory=list)


class Intent(Input):
    id: UUID
    revision: int
    created_at: str
    updated_at: str
    origin: Literal['discovery', 'manual', 'library']
    matches: list[SavedMatch] = Field(default_factory=list)
    library_id: str | None = None
    dataset_version: str | None = None
    discovery_id: UUID | None = None
    candidate_index: int | None = None
    profile_revision: int | None = None
    profile_hash: str | None = None
    match_question: str = ''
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
    note: str = '按院校整理已收藏导师和保存的官网资料。'
