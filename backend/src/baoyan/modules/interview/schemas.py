from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from ..profile_intake.context import Evidence

Track = Literal['comprehensive', 'research', 'foundations', 'english']
Medium = Literal['text', 'voice']
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SessionSettings(Input):
    request_id: UUID
    profile_revision: int | None = Field(default=None, ge=1)
    track: Track = 'comprehensive'
    max_questions: int = Field(default=5, ge=2, le=10)
    target: str = Field(default='', max_length=2000)
    material_id: UUID | None = None
    medium: Medium = 'text'
    mentor_context: str = Field(default='', max_length=300)
    context_note: str = Field(default='', max_length=2000)


class Start(SessionSettings):
    profile_revision: int = Field(ge=1)


class Action(Input):
    request_id: UUID
    expected_revision: int = Field(ge=1)


class Answer(Action):
    question_number: int = Field(ge=1, le=10)
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class Question(Input):
    prompt: Text
    topic: Literal['research', 'foundations', 'english', 'motivation']
    purpose: Text
    evidence_ids: list[str] = Field(max_length=25)


class Criterion(Input):
    name: Literal['切题程度', '表达结构', '依据与边界', '反思深度']
    score: int = Field(ge=1, le=5)
    quote: Annotated[str, StringConstraints(min_length=1, max_length=400)]
    comment: Text


class Feedback(Input):
    retry_prompt: Text | None = None
    criteria: list[Criterion] = Field(min_length=1, max_length=4)
    strengths: list[Text] = Field(max_length=5)
    improvements: list[Text] = Field(min_length=1, max_length=5)
    answer_outline: Text


class Report(Input):
    summary: Text
    strengths: list[Text] = Field(max_length=5)
    next_steps: list[Text] = Field(min_length=1, max_length=6)
    practice_topics: list[Text] = Field(max_length=6)
    answer_refs: list[int] = Field(max_length=10)
    score: float | None = Field(default=None, ge=1, le=5, multiple_of=0.5)


class Generated(Input):
    question: Question | None
    feedback: Feedback | None
    report: Report | None


class Starting(Generated):
    question: Question
    feedback: None
    report: None


class Following(Generated):
    question: Question
    feedback: Feedback
    report: None


class FinalAnswer(Generated):
    question: None
    feedback: Feedback
    report: Report


class Ending(Generated):
    question: None
    feedback: None
    report: Report


class Round(Input):
    second_answer: str | None = None
    stage: str | None = None
    number: int
    question: Question
    answer: str | None = None
    answered_at: str | None = None
    feedback: Feedback | None = None


class MaterialReference(Input):
    id: UUID
    revision: int
    title: str


class Session(Input):
    preparation: dict | None = None
    id: UUID
    request: SessionSettings
    revision: int
    status: Literal['queued', 'generating', 'ready', 'paused', 'error', 'completed', 'cancelled']
    created_at: str
    updated_at: str
    rounds: list[Round]
    evidence: list[Evidence]
    report: Report | None
    error: str | None
    can_retry: bool
    cancel_requested: bool
    material: MaterialReference | None
    model_requests: int
    total_tokens: int
    model: str | None


class SessionSummary(Input):
    id: UUID
    request: SessionSettings
    revision: int
    status: str
    created_at: str
    updated_at: str
    model_requests: int


class Capabilities(Input):
    ready: bool
    max_questions: int = 10
    note: str = 'AI生成练习题；反馈仅针对本次回答，不是院校真题、标准答案或录取判断。'
