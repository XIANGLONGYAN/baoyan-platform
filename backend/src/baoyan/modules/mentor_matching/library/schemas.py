from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class LibraryStatus(BaseModel):
    ready: bool
    dataset_version: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    explanation_configured: bool = False


class MentorSummary(BaseModel):
    id: str
    name: str
    institution: str
    department: str
    scope: str
    city: str | None = None
    title: str = ''
    directions: str = ''
    match_method: str = 'exact'


class SearchResult(BaseModel):
    dataset_version: str
    total: int
    items: list[MentorSummary]
    page: int
    warnings: list[str] = Field(default_factory=list)


class SourceRead(BaseModel):
    id: str
    kind: str
    mentor_id: str | None = None
    data: dict


class MentorDetail(MentorSummary):
    dataset_version: str
    profile: dict
    classification: dict
    sources: list[SourceRead]
    missing_fields: list[str]
    review_count: int
    warnings: list[str]


class ReviewPage(BaseModel):
    dataset_version: str
    total: int
    items: list[SourceRead]


class Facets(BaseModel):
    dataset_version: str
    institutions: list[str]
    cities: list[str]


class RecommendationStart(Input):
    request_id: UUID
    profile_revision: int = Field(ge=1)
    top_k: int = Field(default=5, ge=1, le=10)
    explain: bool = False
    # Explicit additional restrictions. These never override confirmed profile restrictions.
    institutions: list[str] = Field(default_factory=list, max_length=10)
    cities: list[str] = Field(default_factory=list, max_length=10)


class Candidate(BaseModel):
    mentor: MentorSummary
    score: int
    matched_terms: list[str]
    evidence: list[dict]
    condition_status: Literal['satisfied', 'unknown']
    warnings: list[str]
    explanation: str | None = None


class RecommendationRead(BaseModel):
    id: UUID
    status: str
    stage: str
    explanation_status: str
    created_at: str
    dataset_version: str
    dictionary_version: str
    normalization_version: str
    retrieval_version: str
    rule_version: str
    profile_revision: int
    candidates: list[Candidate]
    pending_candidates: list[Candidate] = Field(default_factory=list)
    warnings: list[str]
    error: str | None = None
    can_resume: bool = False
    usage: dict[str, int] = Field(default_factory=dict)


class Compare(Input):
    mentor_ids: list[str] = Field(min_length=1, max_length=3)


class Comparison(BaseModel):
    recommendation_id: UUID
    dataset_version: str
    profile_revision: int
    candidates: list[Candidate]
