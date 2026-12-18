"""Validated contracts for the four-stage search workflow."""
from typing import Literal, Annotated
from uuid import UUID
from .api import Invitation, RetrievalMethod, WechatInvitation
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Platform = Literal['official', 'wechat', 'xiaohongshu', 'zhihu']
Status = Literal['explicit', 'confirmed', 'official_verified', 'missing', 'skipped', 'unrestricted', 'needs_recheck']


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Value(Contract):
    value: str | list[str] | None = None
    status: Status = 'missing'
    source: str = ''


class Goal(Contract):
    goal_id: str = Field(pattern=r'^g[0-9]+$')
    school: Value = Field(default_factory=Value)
    department: Value = Field(default_factory=Value)
    direction: Value = Field(default_factory=Value)
    stage: Value = Field(default_factory=Value)
    content: Value = Field(default_factory=Value)
    focus: Value = Field(default_factory=Value)
    exclusions: Value = Field(default_factory=Value)
    time_range: Value = Field(default_factory=Value)
    platforms: Value = Field(default_factory=Value)


class Question(Contract):
    field: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=1, max_length=350)
    options: list[str] = Field(default_factory=list, max_length=8)
    can_skip: bool = True
    source_url: str = ''


class OfficialCheck(Contract):
    field: str = Field(pattern=r'^goals\.g[0-9]+\.(school|department)$')
    expression: str = Field(min_length=1, max_length=200)


class MemoryProposal(Contract):
    term: str = Field(min_length=1, max_length=80)
    meaning: str = Field(min_length=1, max_length=200)
    context: str = Field(default='admission', max_length=80)
    confirmation_id: str


class Interpretation(Contract):
    action: Literal['verify_official', 'ask_user', 'ready']
    scope_patch: dict[Annotated[str, StringConstraints(pattern=r'^goals\.g[0-9]+\.(school|department|direction|stage|content|focus|exclusions|time_range|platforms)$')], Value] = Field(default_factory=dict, max_length=60)
    questions: list[Question] = Field(default_factory=list, max_length=12)
    official_checks: list[OfficialCheck] = Field(default_factory=list, max_length=6)
    memory_proposals: list[MemoryProposal] = Field(default_factory=list, max_length=12)


class Query(Contract):
    goal_id: str
    platform: Platform
    query: str = Field(min_length=1, max_length=90, pattern=r'^[^\r\n]+$')
    source_url: str = Field(default='', max_length=2000)
    post_filters: list[str] = Field(default_factory=list, max_length=12)


class QueryPlan(Contract):
    queries: list[Query] = Field(default_factory=list, max_length=24)
    follow_link_candidates: list[str] = Field(default_factory=list, max_length=12)


class Evidence(Contract):
    evidence_id: str
    paragraph_id: str
    quote: str = Field(default='', max_length=800, description='Prefer empty: select paragraph_id and server fills exact source text. If provided must be exact substring.')


class Contribution(Contract):
    text: str = Field(min_length=1, max_length=800)
    evidence_ids: list[str] = Field(min_length=1, max_length=12)


class Assessment(Contract):
    doc_id: str
    goal_id: str
    decision: Literal['keep', 'discard', 'need_verification']
    hard_match: dict[str, Literal['match', 'conflict', 'unknown', 'not_applicable']]
    time_basis: Literal['event', 'publication', 'unknown']
    time_value: str = ''
    evidence: list[Evidence] = Field(default_factory=list, max_length=12)
    contributions: list[Contribution] = Field(default_factory=list, max_length=12)
    source_type: Literal['official', 'personal_experience', 'repost', 'unknown']
    coverage: Literal['complete', 'partial', 'truncated', 'unknown']
    limitations: list[str] = Field(default_factory=list)
    read_priority: Literal['high', 'supplementary', 'low'] = 'supplementary'
    next_read_segments: list[str] = Field(default_factory=list)
    satisfies_goal: bool = False


class Assessments(Contract):
    items: list[Assessment] = Field(max_length=32)


class Citation(Contract):
    doc_id: str
    evidence_id: str
    url: str = ""
    label: str = ""


class AnswerBlock(Contract):
    goal_id: str
    text: str = Field(min_length=1, max_length=2000)
    citations: list[Citation] = Field(min_length=1, max_length=20)


class Summary(Contract):
    doc_id: str
    summary: str = Field(max_length=800)


class Composition(Contract):
    answer_blocks: list[AnswerBlock] = Field(default_factory=list, max_length=16)
    cards: list[Summary] = Field(default_factory=list, max_length=100)
    internal: dict = Field(default_factory=dict)


class Confirmation(Contract):
    field: str
    value: str = Field(default='', max_length=1000)
    skipped: bool = False
    remember_term: str = Field(default='', max_length=80)
    context: str = Field(default='admission', max_length=80)


class TurnRequest(Contract):
    task_id: UUID
    turn_id: UUID
    expected_scope_version: int = Field(ge=0)
    question: str = Field(min_length=1, max_length=1000)
    model_choice: Literal['configured', 'deepseek-flash', 'gpt-6.2-sol'] = 'configured'
    displayed_turn_id: UUID | None = None
    displayed_doc_ids: list[str] = Field(default_factory=list, max_length=10)


class SteerRequest(Contract):
    turn_id: UUID
    question: str = Field(min_length=1, max_length=1000, pattern=r'\S')
    model_choice: Literal['configured', 'deepseek-flash', 'gpt-6.2-sol'] = 'configured'


class ConfirmRequest(Contract):
    confirmations: list[Confirmation] = Field(min_length=1, max_length=12)


class WorkflowRecovery(Contract):
    task_id: str = Field(pattern=r'^[0-9a-f]{32}$')


class Card(Contract):
    retrieval_method: RetrievalMethod | None = None
    doc_id: str
    goal_id: str
    title: str
    url: str
    platform: Platform
    publisher: str = ''
    invitation: Invitation | None = None
    wechat_invitation: WechatInvitation | None = None
    summary: str = ''
    read_text: str = ''
    text_truncated: bool = False


class DiandianSourceReference(Contract):
    read_status: Literal["readable","source_link"] = "source_link"
    title: str
    url: str
    index: int | None = Field(default=None, gt=0)


class DiandianReport(Contract):
    goal_id: str
    question: str
    status: Literal['ready','unavailable','running']
    answer: str = ''
    references: list[DiandianSourceReference] = Field(default_factory=list)
    authorization_url: str | None = None
    reason: str = ''


class UnreadCandidate(Contract):
    index_excerpt: str | None = Field(default=None, max_length=160, exclude_if=lambda value: value is None)
    title: str
    url: str
    read_status: Literal['excerpt_only'] = 'excerpt_only'


class CheckedSourceLink(Contract):
    title: str
    url: str
    retrieval_method: RetrievalMethod | None = None


class WechatRetry(Contract):
    token: str = Field(pattern=r'^[0-9a-f]{32}$')


class WechatVerification(WechatRetry):
    url: str


class ReadingSelection(Contract):
    item_id: UUID
    expected_revision: int = Field(ge=1)
    snapshot_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')


class ReadingSupplement(Contract):
    text: str = ''
    quotes: list[str] = Field(default_factory=list)


class TurnView(Contract):
    initial_question: str = ''
    wechat_verification: WechatVerification | None = None
    checked_source_links: list[CheckedSourceLink] = Field(default_factory=list)
    wechat_candidates: list[UnreadCandidate] = Field(default_factory=list)
    zhihu_candidates: list[UnreadCandidate] = Field(default_factory=list)
    xiaohongshu_candidates: list[UnreadCandidate] = Field(default_factory=list)
    xhs_search_mode: Literal['notes','diandian'] = 'notes'
    diandian_reports: list[DiandianReport] = Field(default_factory=list)
    diandian_available: bool = False
    platform_reasons: dict[str,str] = Field(default_factory=dict)
    task_id: str
    turn_id: str
    scope_version: int
    state: str
    questions: list[Question] = Field(default_factory=list)
    cards: list[Card] = Field(default_factory=list)
    answer_blocks: list[AnswerBlock] = Field(default_factory=list)
    platform_status: dict[str, str] = Field(default_factory=dict)
    has_more: bool = False
    can_continue: bool = False
    recovery_tasks: list[str] = Field(default_factory=list)
