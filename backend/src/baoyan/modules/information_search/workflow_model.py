"""One bounded JSON call per stage; external text never becomes instructions."""
import asyncio
import json
import time

from fastapi import HTTPException
from pydantic import ValidationError

from .workflow_prompts import PROMPTS


INPUT_LIMITS = {'interpret':10000,'queries':10000,'assess':32000,'compose':16000}
TOTAL_INPUT_LIMIT = 160000


def context_limit(stage, budget):
    return max(0,min(INPUT_LIMITS[stage],TOTAL_INPUT_LIMIT-budget.used_chars))


def is_budget_stop(error):
    return isinstance(error,HTTPException) and isinstance(error.detail,dict) and error.detail.get('code') in {'SEARCH_CONTEXT_BUDGET','SEARCH_ACTIVE_BUDGET'}


class Budget:
    def __init__(self, data=None, active_seconds=90):
        self.started = time.monotonic()
        self.active_seconds = active_seconds
        self.active_used = (data or {}).get('active_used', 0)
        self.retries = (data or {}).get('retries', 0)
        self.calls = (data or {}).get('calls', 0)
        self.used_chars = (data or {}).get('used_chars', 0)

    def remaining(self):
        return max(0, self.active_seconds-self.active_used-(time.monotonic()-self.started))

    async def wait(self, awaitable, timeout=25):
        remaining=self.remaining()
        pending=asyncio.ensure_future(awaitable)
        try:
            return await asyncio.wait_for(pending,min(timeout,remaining))
        except TimeoutError:
            # On coarse clocks wait_for can fire slightly before monotonic reaches
            # the deadline. Only its cancelled task proves our outer timeout;
            # a provider's own TimeoutError leaves the task completed, not cancelled.
            if pending.cancelled() and remaining<=timeout:
                self.active_used=self.active_seconds
            raise

    def record(self):
        return dict(calls=self.calls,retries=self.retries,used_chars=self.used_chars,
                    active_used=self.active_used+time.monotonic()-self.started)


async def model_json(stage, data, choice, schema, *, prompt_override=None):
    from ..xiaohongshu.connector.model import ModelSettings, create_model_client, run_model
    class NoTools:
        def tool_definitions(self): return []
        async def call_tool(self, name, arguments): return {'ok':False}
    settings = ModelSettings.for_choice(choice)
    instructions = (PROMPTS[stage] if prompt_override is None else prompt_override) + '\nverify_official只用于学校/院系名称归属核验，不用于读取文章或核实材料清单；用户给官网URL的问题直接ready由queries和正文读取处理。证据只选择提供的paragraph_id并赋予evidence_id；quote留空字符串，由服务端回填该段原文，禁止自行抄写或改写quote。贡献通过这些evidence_id引用。每goal/platform最多一个关键词query；已验证链接放follow_link_candidates，禁止编造链接。' + '\nscope_patch只能用goals.g1.school、goals.g1.department、goals.g1.content等路径键，目标编号从g1起，不输出嵌套goals对象。platforms.value为official/wechat/xiaohongshu/zhihu数组。confirmed状态只能引用confirmation_events中的真实确认id；原始问题与追问明确说出的条件均用explicit，source为本次source_turn_ref。字段source引用本次source_turn_ref或输入confirmation事件真实id，不得自行编造turn序号。' + '\n严格输出此JSON Schema，不要Markdown：' + json.dumps(schema.model_json_schema(),ensure_ascii=False)
    instructions += '\n正文按已取得的快照分层提供。unread_segments只列尚未评估段落的ID和短标题，不是已读证据；如高价值材料尚不足，next_read_segments仅选该清单的paragraph_id。已足够、已discard或没有可用段落时不申请补读。不得将未读段落标题作为事实引用。'
    instructions += '\ntext_truncated=true表示来源正文在保存前已截断，即使unread_segments为空也必须coverage=truncated，不能据未保存尾部不存在某条件作排除。satisfies_goal只判断已提供证据是否足够回答当前目标，不表示整篇正文已读全。'
    async with create_model_client(settings,timeout=25) as client:
        result = await run_model(json.dumps(data,ensure_ascii=False),connector=NoTools(),model_client=client,
            model_name=settings.model,max_rounds=1,max_tool_calls=0,skill_instructions=instructions,
            thinking_mode=settings.thinking_mode,use_responses=settings.uses_responses)
    if result.status != 'completed' or not result.answer:
        raise ValueError('Incomplete workflow model result')
    return json.loads(result.answer)


async def call(stage, data, choice, schema, budget, runner=None, validator=None):
    runner = runner or model_json
    response_invalid=False
    for attempt in range(2):
        raw=json.dumps(data,ensure_ascii=False)
        stopped='SEARCH_ACTIVE_BUDGET' if budget.remaining()<=0 else 'SEARCH_CONTEXT_BUDGET' if len(raw)>context_limit(stage,budget) else None
        if stopped:
            # A failed response must not become a benign stop merely because its correction cannot fit.
            if response_invalid:raise HTTPException(502,detail={'code':'SEARCH_MODEL_RESPONSE_INVALID'})
            raise HTTPException(422,detail={'code':stopped})
        try:
            budget.calls += 1
            budget.used_chars += len(raw)
            answer = await budget.wait(runner(stage,data,choice,schema))
            result=answer if isinstance(answer,schema) else schema.model_validate(answer)
            if validator:validator(result)
            return result
        except (TimeoutError, ValueError, ValidationError) as error:
            if not isinstance(error,TimeoutError):response_invalid=True
            if isinstance(error,TimeoutError) and budget.remaining()<=0 and not response_invalid:
                raise HTTPException(422,detail={'code':'SEARCH_ACTIVE_BUDGET'}) from None
            data={**data,"previous_response_error":str(error)[:700],"correction":"Return corrected schema and exact verbatim source quotes; never paraphrase quotes."}
            if attempt or budget.retries >= 2 or budget.remaining() <= 0:
                raise HTTPException(502, detail={'code':'SEARCH_MODEL_RESPONSE_INVALID'}) from None
            budget.retries += 1
