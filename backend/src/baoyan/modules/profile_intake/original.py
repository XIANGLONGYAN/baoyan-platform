"""Original questionnaire payload compatibility without inheriting its credentials."""
from __future__ import annotations

from copy import deepcopy
import math
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .schemas import Issue, ProfileRead, StudentProfile, profile_issues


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
    request_id: UUID
    confirmed: Literal[True]
    data_processing_consent: Literal[True]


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


class OriginalRevisionRead(BaseModel):
    record: ProfileRead
    state: dict | None
    profile: dict | None


class AssistWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payload: dict
    consent: Literal[True]
    request_id: UUID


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


def confirmed_student(raw: dict) -> StudentProfile:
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
            number = float(v)
            if not math.isfinite(number):
                raise ValueError("无效的成绩或年份。")
            background[key] = int(number) if key != "grade_value" and number.is_integer() else number
    return StudentProfile.model_validate(value)


def original_issues(p: StudentProfile) -> list[Issue]:
    issues = profile_issues(p)
    # Original questionnaire permits user direction statements from its dialogue,
    # but never assistant utterances or an unconfirmed AI summary alone.
    conversation = getattr(p.interests, "direction_conversation", {})
    if isinstance(conversation, dict) and any(isinstance(m, dict) and m.get("role") == "user" and str(m.get("text", "")).strip() for m in conversation.get("messages", [])):
        issues = [i for i in issues if not (i.field == "interests" and "写下" in i.message)]
    if p.transition.cross_scope == "想跨到其他学科" and not p.transition.target_discipline.get("id"):
        issues.append(Issue(field="transition", message="请确认想转向的学科。"))
    for name, item in p.constraints.hard_constraints.items():
        if not isinstance(item, dict) or not (item.get("allowed") or item.get("preferred_regions") or str(item.get("description", "")).strip()):
            issues.append(Issue(field="constraints", message=f"请写清“{name}”的具体条件。"))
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
