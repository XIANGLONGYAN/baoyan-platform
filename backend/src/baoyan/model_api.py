"""Existing JSON model transport, shared by materials and interview practice."""
from dataclasses import dataclass, field
import os
import re
from urllib.parse import urlsplit


def provider_status(error, status, headers=None, body=None):
    """Attach only a status and a conservative hint. Never retain the provider response."""
    if isinstance(status, int) and status in (401, 402, 403, 429):
        error.status_code = status
    if status != 429:
        return error
    headers = {str(k).lower(): v for k, v in (headers or {}).items()}
    if str(headers.get('x-should-retry', '')).strip().lower() == 'false':
        return error
    details = body if isinstance(body, dict) else {}
    details = details['error'] if isinstance(details.get('error'), dict) else details
    kind = f"{details.get('type', '')} {details.get('code', '')}".lower()
    if re.search(r'quota|insufficient|balance|billing|payment|credit|permission|auth|invalid|denied|余额|欠费|额度|鉴权|无权',
                 kind + ' ' + str(body), re.I):
        return error
    delay = headers.get('retry-after-ms')
    value, maximum = (delay, 60000) if delay is not None else (headers.get('retry-after'), 60)
    if value is not None:
        value = str(value).strip()
        if re.fullmatch(r'\d{1,5}(?:\.\d{1,3})?', value) and 0 < float(value) <= maximum:
            error.short_rate_limit = True
    elif re.search(r'\b(?:rate_limit(?:_exceeded|_error)?|too_many_requests)\b', kind):
        error.short_rate_limit = True
    return error


class ModelError(ValueError):
    status_code = None
    short_rate_limit = False

    def __init__(self, code, status=503): self.code, self.status = code, status


@dataclass(frozen=True)
class ModelConfig:
    key: str = field(repr=False)
    base: str
    model: str

    @classmethod
    def from_env(cls):
        key = os.environ.get('MODEL_API_KEY') or os.environ.get('DEEPSEEK_API_KEY') or ''
        base = os.environ.get('MODEL_API_BASE') or 'https://api.deepseek.com/v1'
        model = os.environ.get('MODEL_NAME') or os.environ.get('DEEPSEEK_MODEL') or 'deepseek-flash'
        parsed = urlsplit(base)
        if (not key.strip() or parsed.scheme != 'https' or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or not re.fullmatch(r'[A-Za-z0-9._:-]{1,160}', model)):
            raise ModelError('MODEL_NOT_CONFIGURED')
        return cls(key.strip(), base.rstrip('/'), model)


async def private_completion(config, instructions, payload, schema, **options):
    """Model call for a student's own materials: contact and identity values are removed first.
    Other modules (official notices, mentor pages, reading) keep public contact details they must read."""
    from baoyan.modules.profile_intake.privacy import sanitize
    return await json_completion(config, instructions, sanitize(payload), schema, **options)


async def json_completion(config, instructions, payload, schema, *, max_tokens=6500, images=None):
    import json
    from openai import AsyncOpenAI, APIError, APIConnectionError, APITimeoutError
    try:
        async with AsyncOpenAI(api_key=config.key, base_url=config.base, timeout=75, max_retries=0) as client:
            response = await client.chat.completions.create(model=config.model, max_tokens=max_tokens,
                response_format={'type': 'json_object'},
                **({'extra_body': {'thinking': {'type': 'disabled'}}} if urlsplit(config.base).hostname == 'api.deepseek.com' else {}),
                messages=[{'role': 'system', 'content': instructions + '只输出符合以下schema的JSON：' + json.dumps(schema.model_json_schema(), ensure_ascii=False)},
                          {'role': 'user', 'content': ([{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}] + [{'type': 'image_url', 'image_url': {'url': value, 'detail': 'original'}} for value in images]) if images else json.dumps(payload, ensure_ascii=False)}])
    except (APITimeoutError, APIConnectionError): raise ModelError('MODEL_UNAVAILABLE') from None
    except APIError as error:
        status = getattr(error, 'status_code', None)
        failure = ModelError('MODEL_QUOTA' if status in (402, 429) else 'MODEL_UNAVAILABLE')
        raise provider_status(failure, status, getattr(getattr(error, 'response', None), 'headers', None),
                              getattr(error, 'body', None)) from None
    try:
        if not response.choices or response.choices[0].finish_reason != 'stop': raise ValueError('incomplete')
        result = schema.model_validate_json(response.choices[0].message.content)
    except (ValueError, TypeError): raise ModelError('MODEL_INVALID_RESULT') from None
    usage = {'model_requests': 1}
    if response.usage:
        usage.update({name: int(getattr(response.usage, name, 0) or 0) for name in ('prompt_tokens', 'completion_tokens', 'total_tokens')})
    return result, usage, config.model
