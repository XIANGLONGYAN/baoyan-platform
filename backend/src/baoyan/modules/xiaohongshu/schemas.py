"""The source of truth for the research API and persisted task snapshots."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


ModelChoice = Literal["deepseek-flash", "gpt-6.2-sol", "configured"]


class WorkspaceCapabilities(Model):
    model_configured: bool
    model_options: list[ModelChoice] = Field(default_factory=list)
    default_model: ModelChoice | None = None
    collection_enabled: bool = True
    scope: Literal["configuration_only"] = "configuration_only"


Keyword = Annotated[str, StringConstraints(min_length=1, max_length=200, strip_whitespace=True)]


class Limits(Model):
    max_searches: int = Field(default=3, ge=1, le=5)
    max_notes: int = Field(default=5, ge=1, le=20)
    max_model_rounds: int = Field(default=6, ge=1, le=12)
    max_tool_calls: int = Field(default=12, ge=1, le=30)
    timeout_seconds: int = Field(default=300, ge=10, le=900)


class ResearchRequest(Model):
    mode: Literal["collect", "research"] = "research"
    question: str | None = Field(default=None, min_length=1, max_length=4000)
    keywords: list[Keyword] = Field(default_factory=list, max_length=5)
    school: str | None = Field(default=None, min_length=1, max_length=200)
    discipline: str | None = Field(default=None, min_length=1, max_length=200)
    phase: str | None = Field(default=None, min_length=1, max_length=200)
    summarize: bool = False
    model_choice: ModelChoice | None = None
    limits: Limits = Field(default_factory=Limits)

    @model_validator(mode="after")
    def validate_task(self):
        if self.mode == "research" and not self.question:
            raise ValueError("research 模式需要 question")
        if self.mode == "collect" and not self.keywords:
            raise ValueError("collect 模式需要 keywords")
        if len(self.keywords) > self.limits.max_searches:
            raise ValueError("关键词数量不能超过 max_searches")
        self.keywords = list(dict.fromkeys(self.keywords))
        return self

    @property
    def needs_model(self) -> bool:
        return self.mode == "research" or self.summarize


class Issue(Model):
    code: str
    message: str


class SkillVersion(Model):
    name: str
    sha256: str


class SourceRecord(Model):
    note_id: str
    title: str
    source_url: str
    queries: list[str] = Field(default_factory=list)
    fetched_at: str
    detail_read: bool = False
    text: str | None = None
    text_truncated: bool = False
    image_urls: list[str] = Field(default_factory=list)
    images_read: bool = False
    published_at_raw: int | str | None = None
    detail_error: str | None = None


class Counts(Model):
    searches: int = 0
    notes_read: int = 0
    model_rounds: int = 0
    tool_calls: int = 0


class ResearchResult(Model):
    answer: str | None = None
    sources: list[SourceRecord] = Field(default_factory=list)
    warnings: list[Issue] = Field(default_factory=list)
    counts: Counts = Field(default_factory=Counts)
    skill: SkillVersion | None = None
    coverage: str = "仅本次关键词搜索的有限结果；图片内容未识别，不代表平台全部相关信息。"


TaskStatus = Literal["queued", "running", "succeeded", "partial", "failed", "cancelled", "interrupted"]
TERMINAL_STATUSES = frozenset({"succeeded", "partial", "failed", "cancelled", "interrupted"})


class ExecutionOutcome(Model):
    status: Literal["succeeded", "partial", "failed", "cancelled"]
    result: ResearchResult
    error: Issue | None = None


class TaskRecord(Model):
    id: str
    owner_id: str
    status: TaskStatus
    stage: str
    created_at: str
    updated_at: str
    started_at: str | None = None
    finished_at: str | None = None
    request: ResearchRequest
    result: ResearchResult = Field(default_factory=ResearchResult)
    error: Issue | None = None
    cancel_requested: bool = False
    login_retry_exhausted: bool = False
    login_retry_available: bool = False
    login_demo_qr_available: bool = False


class ConnectionStatus(Model):
    status: Literal["logged_in", "not_logged_in", "unknown"]


class LoginDemoQr(Model):
    qr_id: str | None = None
    image: str | None = None
    expires_at: int | None = None
