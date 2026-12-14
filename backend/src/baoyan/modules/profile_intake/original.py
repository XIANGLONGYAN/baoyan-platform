"""Original questionnaire payload compatibility without inheriting its credentials."""
from __future__ import annotations

from copy import deepcopy
import math
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .schemas import Issue, ProfileCorrection, ProfileRead, StudentProfile, profile_issues


class OriginalDraftWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: dict
    expected_revision: int = Field(ge=0, strict=True)


class OriginalDraftRead(BaseModel):
    state: dict
    draft_revision: int
    updated_at: str


class OriginalConfirmWrite(OriginalDraftWrite):
    profile: dict
    review_changes: list[ProfileCorrection] = Field(default_factory=list, max_length=12)
    request_id: UUID
    confirmed: Literal[True]
    data_processing_consent: Literal[True]
    allow_incomplete: bool = Field(default=False, strict=True)


class AssistStatus(BaseModel):
    ready: bool
    provider: Literal["deepseek"] = "deepseek"
    requested_model: str
    scope: Literal["configuration_only"] = "configuration_only"


class OriginalStateRead(BaseModel):
    state: dict | None
    profile_revision: int
    draft_revision: int
    latest: ProfileRead | None
    ai: AssistStatus
    last_saved_at: str | None = None
    questionnaire_complete: bool = False


class OriginalRevisionRead(BaseModel):
    record: ProfileRead
    state: dict | None
    profile: dict | None


class AssistWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payload: dict
    consent: Literal[True]
    request_id: UUID


class ReviewTurn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    consent: Literal[True]
    mode: Literal['questionnaire', 'edit']
    expected_revision: int = Field(ge=0, strict=True)
    answers: list[str] = Field(max_length=3)
    questions: list[str] = Field(default_factory=list, max_length=3)
    student_profile: dict | None = None


class ReviewExperience(BaseModel):
    name: str
    contribution: str


class ReviewReply(BaseModel):
    summary: str
    question: str
    changes: list[ProfileCorrection]
    record_previews: dict[str, ReviewExperience] = Field(default_factory=dict)


Operation = Literal["parse-resume", "suggest-fields", "clarify-direction", "analyze-profile", "polish-resume"]


def private_state(state: dict) -> dict:
    value = deepcopy(state)
    # The old app's bearer links are never account authorization in this platform.
    def clear(snapshot):
        snapshot.pop("collection", None)
        snapshot.pop("notification", None)
        snapshot.pop("collection_confirmation", None)
        snapshot.pop("collection_error", None)
        snapshot["collection_consent"] = False
        for key in ("questionnaire", "state"):
            if isinstance(snapshot.get(key), dict):
                clear(snapshot[key])
    clear(value)
    return value


def confirmed_student(raw: dict, *, allow_incomplete: bool = False) -> StudentProfile:
    value = deepcopy(raw)
    model = StudentProfile()
    for key in StudentProfile.model_fields:
        section = value.get(key)
        if not isinstance(section, dict):
            section = {}
        defaults = getattr(model, key).model_dump()
        for field, default in defaults.items():
            if section.get(field) is None:
                section[field] = default
        value[key] = section
    background = value["background"]
    for key in ("entry_year", "rank", "cohort", "grade_value"):
        v = background.get(key)
        if v is None or v == "":
            background[key] = None
        elif isinstance(v, str):
            try:
                number = float(v)
                if not math.isfinite(number):
                    raise ValueError("无效的成绩或年份。")
                background[key] = int(number) if key != "grade_value" and number.is_integer() else number
            except ValueError:
                if not allow_incomplete:
                    raise
                background[key] = None
    if not allow_incomplete:
        return StudentProfile.model_validate(value)
    # Partial saves keep valid siblings and original answers. Never invent a replacement fact.
    result = {}
    for key in StudentProfile.model_fields:
        section_model = type(getattr(model, key))
        section = value[key]
        defaults = getattr(model, key).model_dump()
        for _attempt in range(200):
            if key == "background":
                # Cross-field validators report a section-level error; clear only the related pair.
                for name in ("entry_year", "rank", "cohort", "grade_value"):
                    try:
                        n = section.get(name)
                        if n is not None and (not isinstance(n, (int, float)) or isinstance(n, bool)
                            or not math.isfinite(n) or n < (2000 if name == "entry_year" else 0 if name == "grade_value" else 1)
                            or (name != "grade_value" and (not float(n).is_integer() or name == "entry_year" and n > 2100))):
                            section[name] = None
                    except (ValueError, TypeError, OverflowError):
                        section[name] = None
                rank, cohort = section.get("rank"), section.get("cohort")
                if (rank is None) != (cohort is None) or rank is not None and rank > cohort:
                    section.update(rank=None, cohort=None)
                score, scale = section.get("grade_value"), section.get("grade_scale")
                maximum = re.match(r"^\s*(\d+(?:\.\d+)?)\s*分制", scale) if isinstance(scale, str) else None
                if (score is not None) != (isinstance(scale, str) and bool(scale.strip())) or maximum and score is not None and score > float(maximum[1]):
                    section.update(grade_value=None, grade_scale="")
            try:
                result[key] = section_model.model_validate(section)
                break
            except ValidationError as error:
                # Remove one invalid leaf per pass so list indices cannot shift under another error.
                location = error.errors()[0]["loc"]
                if not location:
                    result[key] = section_model()
                    break
                target = section
                for part in location[:-1]:
                    target = target[part]
                leaf = location[-1]
                if isinstance(target, list):
                    target.pop(leaf)
                elif len(location) == 1 and leaf in defaults:
                    target[leaf] = deepcopy(defaults[leaf])
                else:
                    target.pop(leaf, None)
        else:
            # An error the cleanup cannot remove must not loop forever; drop only this section.
            result[key] = section_model()
    return StudentProfile(**result)


def original_issues(p: StudentProfile) -> list[Issue]:
    issues = profile_issues(p)
    # Original questionnaire permits user direction statements from its dialogue,
    # but never assistant utterances or an unconfirmed AI summary alone.
    conversation = getattr(p.interests, "direction_conversation", {})
    if isinstance(conversation, dict) and any(isinstance(m, dict) and m.get("role") == "user" and str(m.get("text", "")).strip() for m in conversation.get("messages", [])):
        issues = [i for i in issues if not (i.field == "interests" and "写下" in i.message)]
    exams = getattr(p.english, "exams", {})
    if not isinstance(exams, dict):
        return issues + [Issue(field="english", message="考试记录格式不正确。")]
    for name, exam in exams.items():
        valid = isinstance(exam, dict) and exam.get("status")
        if valid and exam["status"] != "已出成绩":
            continue
        try:
            if name == "GRE":
                v, q, w = (float(exam[k]) for k in ("verbal", "quantitative", "writing"))
                valid = v.is_integer() and q.is_integer() and 130 <= v <= 170 and 130 <= q <= 170 and 0 <= w <= 6 and (w * 2).is_integer()
            else:
                maximum = 9 if name == "雅思" else (6 if exam.get("scale") == "6分制" else 120) if name == "托福" else 710 if name in {"四级", "六级"} else math.inf
                score = float(exam["score"])
                valid = math.isfinite(score) and 0 <= score <= maximum and (name not in {"托福", "其他考试"} or bool(exam.get("scale")))
        except (ValueError, TypeError, KeyError, AttributeError):
            valid = False
        if not valid:
            issues.append(Issue(field="english", message=f"请核对“{name}”的成绩与计分制。"))
    return issues
