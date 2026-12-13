"""Turn one user instruction into bounded edits of their keyword watches."""
import json
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal
from .scheduled import Channel, Rule, Scope, XHS_PEERS
from .digest_model import _NoTools
from ..xiaohongshu.connector.model import ModelSettings, create_model_client, run_model


class Instruction(BaseModel):
    instruction: str = Field(min_length=2, max_length=1200)
    selected_channel: Channel = 'web'


class Changes(BaseModel):
    model_config = ConfigDict(extra='forbid')
    channels: list[Channel] = Field(min_length=1, max_length=4)
    keywords: list[str] | None = None
    scopes: list[Scope] | None = None
    interval_value: int | None = None
    interval_unit: Literal['minute','hour','day','week'] | None = None
    time_of_day: str | None = None


def _xhs_channel(selected, previous):
    if selected in XHS_PEERS and selected in previous:
        return selected
    # Match the single source tab. A tie goes to the current provider.
    primary, legacy = previous.get('diandian'), previous.get('xiaohongshu')
    if primary and primary.enabled:
        return 'diandian'
    if legacy and (legacy.enabled or (legacy.keywords and not (primary and primary.keywords))):
        return 'xiaohongshu'
    return 'diandian'


async def plan(body, previous, followed):
    prompt = """把用户指令解析为 JSON，仅输出明确要改的字段。channels必填：公开网页=web，知乎=zhihu，小红书=diandian；只选明示来源，否则仅selected_channel。keywords是主题短词；scopes是[{school,department}]。时间采用北京时间HH:MM；间隔同时输出interval_value与interval_unit(minute/hour/day/week)，半天=12 hour。仅改频率或时间时不输出关键词与院校。若要求每周固定星期、仅工作日、一次性、或不支持的来源/行为，返回{"unsupported":true}，不擅自近似。“每天/每N小时/半天/一周”加当日时刻均支持。例：每天下午推送某大学的夏令营公开网页，若明确15:30，可以输出 {"channels":["web"],"keywords":["夏令营"],"scopes":[{"school":"某大学","department":""}],"time_of_day":"15:30","interval_value":1,"interval_unit":"day"}。不填造信息。"""
    try:
        settings = ModelSettings.for_choice('deepseek-flash')
        async with create_model_client(settings, timeout=35) as client:
            reply = await run_model(json.dumps(body.model_dump(),ensure_ascii=False),connector=_NoTools(),
                model_client=client,model_name=settings.model,max_rounds=1,max_tool_calls=0,
                skill_instructions=prompt,thinking_mode=settings.thinking_mode,use_responses=settings.uses_responses)
        if reply.status != 'completed':
            raise ValueError('model unavailable')
        raw = json.loads(reply.answer.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip())
        if not isinstance(raw,dict) or raw.get('unsupported'):
            raise HTTPException(422,detail={'code':'WATCH_INSTRUCTION_UNSUPPORTED'})
        changes = Changes.model_validate(raw)
        patch = changes.model_dump(exclude_none=True,exclude={'channels'})
        if not patch or ('interval_value' in patch) != ('interval_unit' in patch):
            raise HTTPException(422,detail={'code':'WATCH_INSTRUCTION_INVALID'})
        result = {}
        xhs_channel = _xhs_channel(body.selected_channel, previous)
        for channel in dict.fromkeys(xhs_channel if c in XHS_PEERS else c for c in changes.channels):
            rule = previous.get(channel, Rule())
            fields = {**rule.model_dump(), **patch, 'enabled':rule.enabled if channel in previous else True}
            fields['time_of_day'] = fields.get('time_of_day') or '12:00'
            if not fields.get('scopes') and not followed:
                raise HTTPException(422,detail={'code':'SCHOOL_SCOPE_REQUIRED'})
            result[channel] = Rule.model_validate(fields)
        return result
    except (ValidationError, json.JSONDecodeError) as error:
        raise HTTPException(422,detail={'code':'WATCH_INSTRUCTION_INVALID'}) from error
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(503,detail={'code':'WATCH_MODEL_UNAVAILABLE'}) from error
