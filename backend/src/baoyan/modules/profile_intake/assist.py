"""Bounded DeepSeek JSON assistance migrated from the original questionnaire.

Credentials stay in the server environment. Durable reservation prevents a retry
of the same request from making another paid call, including after a restart.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator

from .original import AssistStatus, AssistWrite
from .store import ProfileStore, RevisionConflict, canonical
from .review import REVIEW_PROMPT, review_output

PROMPTS = json.loads(Path(__file__).with_name("original-prompts.json").read_text(encoding="utf-8"))
PROMPTS["profile-review"] = REVIEW_PROMPT


class AssistanceError(ValueError):
    def __init__(self, code: str, message: str, status: int = 503):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)


@dataclass(frozen=True)
class DeepSeekSettings:
    key: str = field(repr=False)
    model: str
    base: str = "https://api.deepseek.com/v1"

    @classmethod
    def from_env(cls):
        key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        model = os.environ.get("DEEPSEEK_MODEL", "").strip() or "deepseek-flash"
        if not key:
            base = os.environ.get("MODEL_API_BASE", "").strip()
            if urlsplit(base).hostname == "api.deepseek.com" and urlsplit(base).scheme == "https":
                key = os.environ.get("MODEL_API_KEY", "").strip()
                model = os.environ.get("MODEL_NAME", "").strip() or model
        if not key or os.environ.get("PROFILE_AI_ENABLED", "1") == "0":
            raise AssistanceError("MODEL_NOT_CONFIGURED", "智能辅助尚未启用，可以继续手动填写。")
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,160}", model):
            raise AssistanceError("MODEL_NOT_CONFIGURED", "模型配置无效，请联系管理员。")
        return cls(key=key, model=model)


def status() -> AssistStatus:
    try:
        config = DeepSeekSettings.from_env()
        return AssistStatus(ready=True, requested_model=config.model)
    except AssistanceError:
        return AssistStatus(ready=False, requested_model="deepseek-flash")


def obj(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


STRING = {"type": "string", "maxLength": 6000}


def array(item, maximum=30):
    return {"type": "array", "items": item, "maxItems": maximum}


OUTCOME = obj(type=STRING, name=STRING, status=STRING, authorship=STRING, venue=STRING, contribution=STRING)
FACTS = obj(**{k: STRING for k in ("name", "phone", "email", "school", "major", "rank", "cohort", "rank_basis", "grade_value", "grade_scale")},
            english=array(obj(type=STRING, language=STRING, score=STRING, scale=STRING), 12),
            experiences=array(obj(name=STRING, organization=STRING, role=STRING, period=STRING, topic=STRING,
                                  tasks=array(STRING), types=array(STRING), contribution=STRING, outcomes=array(OUTCOME, 8)), 8))
SUMMARY = obj(domain=STRING, methods=STRING, strengths=STRING, scope=STRING, unknowns=STRING)
SECTIONS = ("background", "strengths", "goals", "application_range", "contact_strategy", "uncertainties")
SCHEMAS = {
    "profile-review": obj(summary={"type": "string", "minLength": 1, "maxLength": 500},
                          question={"type": "string", "maxLength": 220},
                          changes=array(obj(field={"type": "string", "enum": ["experience", "topic", "regions", "guidance", "career", "supplement"]},
                                            value={"type": "string", "minLength": 1, "maxLength": 1200},
                                            record={"type": "integer", "minimum": 0}), 12)),
    "parse-resume": FACTS,
    "suggest-fields": obj(field_ids=array(STRING, 10)),
    "clarify-direction": obj(done={"type": "boolean"}, question=STRING, summary=SUMMARY),
    "analyze-profile": obj(**{k: obj(analysis={"type": "string", "minLength": 1, "maxLength": 3500}, evidence=array({"type": "string", "maxLength": 1000}, 12)) for k in SECTIONS}),
    "polish-resume": obj(rewrites=array(obj(index={"type": "integer", "minimum": 0}, topic=STRING, contribution=STRING))),
}


def schema_example(schema: dict):
    if schema.get("type") == "object":
        return {key: schema_example(value) for key, value in schema["properties"].items()}
    if schema.get("type") == "array":
        return []
    if schema.get("type") == "boolean":
        return True
    if schema.get("type") in {"integer", "number"}:
        return 0
    return ""


def _input(operation: str, payload: dict) -> tuple[str, dict]:
    if operation == "profile-review":
        return canonical({k: v for k, v in payload.items() if k != "record_ids"}), payload
    if operation == "parse-resume":
        text = payload.get("text")
        if isinstance(text, str) and text.strip():
            if len(text) > 45000:
                raise AssistanceError("INVALID_ASSIST_INPUT", "文字过长，请控制在45000字以内。", 422)
            return text, {}
        files = payload.get("files")
        if not isinstance(files, list) or not 1 <= len(files) <= 3:
            raise AssistanceError("INVALID_ASSIST_INPUT", "请选择1至3份材料。", 422)
        texts = []
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str) or len(item["text"]) > 45000:
                raise AssistanceError("INVALID_ASSIST_INPUT", "请先在浏览器读取PDF、DOCX或TXT为文字。", 422)
            filename = re.sub(r"[\\/]", "_", str(item.get("filename", "材料")))[:160]
            texts.append(f"材料名称：{filename}\n{item['text']}")
        return "\n\n".join(texts), {}
    if operation == "suggest-fields":
        major = payload.get("major")
        if not isinstance(major, str) or not major.strip() or len(major) > 200:
            raise AssistanceError("INVALID_ASSIST_INPUT", "请填写200字以内的专业或领域名称。", 422)
        return canonical({"major": major, "catalog": [{k: row[k] for k in ("id", "group", "name")} for row in PROMPTS["catalog"]]}), {}
    if operation == "clarify-direction":
        messages = payload.get("messages")
        if not isinstance(payload.get("context"), dict) or not isinstance(messages, list) or len(messages) > 7:
            raise AssistanceError("INVALID_ASSIST_INPUT", "方向对话格式不正确。", 422)
        for message in messages:
            if not isinstance(message, dict) or message.get("role") not in {"user", "assistant"} or not isinstance(message.get("text"), str) or len(message["text"]) > 4000:
                raise AssistanceError("INVALID_ASSIST_INPUT", "方向对话格式不正确。", 422)
        rounds = sum(m["role"] == "user" for m in messages)
        if rounds > 3:
            raise AssistanceError("INVALID_ASSIST_INPUT", "最多三轮回答，请确认方向摘要。", 422)
        finish = payload.get("finish") is True or rounds >= 3
        return canonical({"context": payload["context"], "messages": [{"role": m["role"], "text": m["text"]} for m in messages], "finish": finish}), {"finish": finish}
    if operation == "analyze-profile":
        if not isinstance(payload.get("student_profile"), dict):
            raise AssistanceError("INVALID_ASSIST_INPUT", "请先填写个人背景与偏好。", 422)
        return canonical({k: payload.get(k) for k in ("student_profile", "matching_policy", "completion", "evidence_gaps")}), {}
    if operation == "polish-resume":
        profile = payload.get("profile")
        if not isinstance(profile, dict):
            raise AssistanceError("INVALID_ASSIST_INPUT", "请先填写并确认个人事实。", 422)
        projects = profile.get("experience", {}).get("projects", [])
        if not isinstance(projects, list) or len(projects) > 30 or any(not isinstance(p, dict) for p in projects):
            raise AssistanceError("INVALID_ASSIST_INPUT", "经历内容格式不正确。", 422)
        return canonical({"projects": [{"index": i, "topic": p.get("topic") or "", "contribution": p.get("contribution") or ""} for i, p in enumerate(projects)]}), {"profile": deepcopy(profile), "contact": payload.get("contact") if isinstance(payload.get("contact"), dict) else {}}
    raise AssistanceError("INVALID_ASSIST_INPUT", "不支持的智能操作。", 422)


async def call_model(settings: DeepSeekSettings, operation: str, content: str) -> tuple[dict, dict]:
    # Explicit DeepSeek destination and no SDK retries: ambiguous failures may bill.
    from openai import AsyncOpenAI, APIError, APIConnectionError, APITimeoutError
    schema = SCHEMAS[operation]
    try:
        async with AsyncOpenAI(api_key=settings.key, base_url=settings.base, timeout=55, max_retries=0) as client:
            response = await client.chat.completions.create(model=settings.model, stream=False, max_tokens=6500,
                response_format={"type": "json_object"}, extra_body={"thinking": {"type": "disabled"}},
                messages=[{"role": "system", "content": PROMPTS[operation] + "\n只输出符合以下JSON schema的JSON对象：" + canonical(schema)
                           + "\nJSON格式示例（示例空字符串请以有依据的分析或未知说明替换）：" + canonical(schema_example(schema))},
                          {"role": "user", "content": content}])
    except (APITimeoutError, APIConnectionError):
        raise AssistanceError("MODEL_UNAVAILABLE", "模型连接失败或超时；本次调用可能已产生供应商费用，请稍后手动重试。") from None
    except APIError as error:
        status_code = getattr(error, "status_code", None)
        if status_code in {402, 429}:
            raise AssistanceError("MODEL_QUOTA", "模型额度不足或请求过于频繁，请联系管理员检查。", 429) from None
        raise AssistanceError("MODEL_UNAVAILABLE", "模型服务暂时无法完成请求，请稍后手动重试。") from None
    if not response.choices or response.choices[0].finish_reason != "stop":
        raise AssistanceError("MODEL_INVALID_OUTPUT", "模型输出未完成，请减少材料后重试。")
    try:
        result = json.loads(response.choices[0].message.content or "", parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite")))
        if not isinstance(result, dict) or list(Draft202012Validator(schema).iter_errors(result)):
            raise ValueError("schema")
    except (ValueError, TypeError):
        raise AssistanceError("MODEL_INVALID_OUTPUT", "模型返回字段不符合要求，请重试或减少材料。") from None
    now = datetime.now(timezone.utc).isoformat()
    usage = response.usage
    model_usage = {"provider": "deepseek", "endpoint": settings.base + "/chat/completions", "requested_model": settings.model,
                   "returned_model": response.model if isinstance(response.model, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,160}", response.model) else None,
                   "checked_at": now, "token_usage": {key: getattr(usage, key) for key in ("prompt_tokens", "completion_tokens", "total_tokens") if usage is not None and isinstance(getattr(usage, key, None), int) and getattr(usage, key) >= 0}}
    return result, model_usage


def _output(operation: str, result: dict, context: dict) -> dict:
    if list(Draft202012Validator(SCHEMAS[operation]).iter_errors(result)):
        raise AssistanceError("MODEL_INVALID_OUTPUT", "模型返回字段不符合要求，请重试或减少材料。")
    if operation == "profile-review":
        try:
            return review_output(result, context)
        except (ValueError, TypeError):
            raise AssistanceError("MODEL_INVALID_OUTPUT", "建议与本次信息不一致，请重新核对。") from None
    if operation == "parse-resume":
        # These values were removed from model input and cannot be recovered by inference.
        result["phone"] = result["email"] = ""
        for experience in result["experiences"]:
            experience["types"] = [t for t in experience["types"] if t in PROMPTS["experience_types"]]
            experience["tasks"] = [t for t in experience["tasks"] if t in PROMPTS["tasks"]]
        return {"facts": result}
    if operation == "suggest-fields":
        known = {row["id"] for row in PROMPTS["catalog"]}
        ids = list(dict.fromkeys(i for i in result["field_ids"] if i in known))[:3]
        if not ids:
            raise AssistanceError("MODEL_INVALID_OUTPUT", "暂未识别到合适学科，请手动选择。")
        return {"field_ids": ids, "requires_user_confirmation": True}
    if operation == "clarify-direction":
        if context["finish"] and (not result["done"] or result["question"]):
            raise AssistanceError("MODEL_INVALID_OUTPUT", "方向摘要未完成，请重试。")
        return result
    if operation == "analyze-profile":
        return {"analysis": result, "framework_version": "admissions-portrait.v1.1", "generated_at": datetime.now(timezone.utc).isoformat(), "admissions_data_verified": False}
    profile = context["profile"]
    projects = profile.get("experience", {}).get("projects", [])
    seen = set()
    for rewrite in result["rewrites"]:
        index = rewrite["index"]
        if index >= len(projects) or index in seen:
            continue
        seen.add(index)
        for key in ("topic", "contribution"):
            original, revised = projects[index].get(key), rewrite[key][:1500]
            if original and revised and set(re.findall(r"\d+(?:\.\d+)?", revised)) <= set(re.findall(r"\d+(?:\.\d+)?", str(original))):
                projects[index][key] = revised
    background, contact = profile.get("background", {}), context["contact"]
    lines = [contact.get("name") or "个人简历（姓名待补充）", " · ".join(str(background.get(k) or "") for k in ("school", "major"))]
    if background.get("grade_value"):
        lines.append(f"成绩：{background['grade_value']} {background.get('grade_scale') or ''}")
    for p in projects:
        lines.append("\n".join(str(v) for v in [p.get("name"), p.get("period"), p.get("topic"), p.get("contribution"), *[" · ".join(str(o.get(k) or "") for k in ("name", "status")) for o in p.get("outcomes", []) if isinstance(o, dict)]] if v))
    return {"profile": profile, "text": "\n\n".join(v for v in lines if v.strip()), "requires_user_review": True}


def model_content(content: str) -> str:
    """Keep contact and identity values out of both structured context and resume text."""
    private_keys = {"phone", "mobile", "telephone", "email", "id_number", "id_card", "identity_number", "身份证号", "电话", "邮箱"}
    def clear(value):
        if isinstance(value, dict):
            return {key: clear(child) for key, child in value.items() if key.lower() not in private_keys}
        if isinstance(value, list):
            return [clear(child) for child in value]
        return value
    try:
        content = canonical(clear(json.loads(content)))
    except (ValueError, TypeError):
        pass
    for pattern in (
        r"(?i)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
        r"(?<!\d)\d{17}[0-9Xx](?!\d)",
        r"(?<!\d)\d{15}(?!\d)",
        r"(?<!\d)(?:\+?86[ -]*)?1[3-9](?:[ -]*\d){9}(?!\d)",
        r"(?<!\d)0\d{2,3}[ -]?\d{7,8}(?!\d)",
        r"\+\d[\d ()-]{6,}\d",
    ):
        content = re.sub(pattern, "[已移除联系方式或证件号]", content)
    return content


def local_contact(text: str) -> dict:
    """Phone and email read from the uploaded resume itself; the model never sees them."""
    text = re.sub(r"(?m)^材料名称：.*$", "", text)  # file names are not contact details
    email = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    phone = re.search(r"(?<!\d)(?:\+?86[ -]*)?1[3-9](?:[ -]*\d){9}(?!\d)", text)
    return {"phone": phone.group(0).strip()[:40] if phone else "", "email": email.group(0)[:120] if email else ""}


async def execute(store: ProfileStore, owner: str, operation: str, request: AssistWrite) -> dict:
    settings = DeepSeekSettings.from_env()
    content, context = _input(operation, request.payload)
    source = content
    from .privacy import redact_text, private_values
    latest = store.status(owner).latest
    content = redact_text(content, private_values(latest) if latest else ())
    if len(content) > 380000:
        raise AssistanceError("INVALID_ASSIST_INPUT", "本次分析内容过多，请减少材料。", 413)
    try:
        limit = int(os.environ.get("DAILY_AI_CALL_LIMIT", "200"))
        if not 1 <= limit <= 10000:
            raise ValueError()
    except ValueError:
        raise AssistanceError("MODEL_NOT_CONFIGURED", "智能调用上限配置无效，请联系管理员。") from None
    day = (datetime.now(timezone.utc) + timedelta(hours=8)).date().isoformat()
    fingerprint = hashlib.sha256(canonical([operation, request.payload]).encode()).hexdigest()
    state, previous = store.reserve_assist(owner, str(request.request_id), fingerprint, day, limit)
    if state == "succeeded":
        return previous
    if state == "failed":
        raise AssistanceError(previous["code"], previous["message"], previous["status"])
    if state == "running":
        raise AssistanceError("MODEL_REQUEST_RUNNING", "同一次智能请求仍在处理或已中断，请勿重复发送。", 409)
    if state == "budget_exhausted":
        raise AssistanceError("MODEL_DAILY_LIMIT", "今日智能分析额度已达到上限，请稍后再试。", 429)
    try:
        result, usage = await call_model(settings, operation, model_content(content))
        output = {**_output(operation, result, context), "model_usage": usage}
        if operation == "parse-resume":
            output["facts"].update(local_contact(source))
    except AssistanceError as error:
        store.finish_assist(owner, str(request.request_id), succeeded=False, result={"code": error.code, "message": error.message, "status": error.status})
        raise
    except Exception:
        error = AssistanceError("MODEL_UNAVAILABLE", "智能处理暂时失败，请稍后手动重试；失败调用的费用以供应商记录为准。")
        store.finish_assist(owner, str(request.request_id), succeeded=False, result={"code": error.code, "message": error.message, "status": error.status})
        raise error from None
    store.finish_assist(owner, str(request.request_id), succeeded=True, result=output)
    return output
