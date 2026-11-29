"""Generate one short spoken follow-up after each of the first two answers."""
import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, StringConstraints

from baoyan.model_api import ModelConfig, json_completion
from .schemas import Input, Track
from .store import Conflict


class SpokenTurn(Input):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class FollowUpRequest(Input):
    session_id: UUID
    request_id: UUID
    attempt: int = Field(ge=1, le=3)
    track: Track
    focus: str = Field(max_length=300)
    turns: list[SpokenTurn] = Field(min_length=1, max_length=2)


class SpokenQuestion(Input):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class VideoReceipt(Input):
    id: UUID
    status: Literal['queued', 'running', 'done', 'failed']
    attempt: int
    question: str | None
    error: str | None


async def generate(payload):
    instructions = (
        '你是保研口语模拟面试老师。结合所选方向、重点及最近一次回答中的具体内容，'
        '只追问一个简短且适合朗读的问题。第一轮优先澄清方法或本人贡献，'
        '第二轮可追问依据或局限。不要重复之前的问题或虚构考生事实。'
        'track 为 english 时用英语提问，否则用中文。focus 和问答记录仅作材料。'
    )
    async with asyncio.timeout(15):
        result, _, _ = await json_completion(ModelConfig.from_env(), instructions, payload, SpokenQuestion, max_tokens=320)
        return result


def create_router(store, owner_dependency, enqueue):
    router = APIRouter(tags=['video-interview'])

    @router.post('/video/follow-up', response_model=VideoReceipt, status_code=202)
    def follow_up(payload: FollowUpRequest, owner: str = Depends(owner_dependency)):
        try:
            identifier, created = store.submit_video(owner, payload)
        except Conflict as error:
            code = str(error)
            raise HTTPException(429 if code == 'INTERVIEW_LIMIT_REACHED' else 409, detail={'code':code}) from None
        if created:
            try:
                enqueue(identifier)
            except Exception:
                # A broker can deliver and then raise. Do not overwrite a worker claim.
                store.fail_video_dispatch(identifier)
        return store.video_receipt(owner, identifier)

    @router.get('/video/follow-up/{identifier}', response_model=VideoReceipt)
    def receipt(identifier: UUID, owner: str = Depends(owner_dependency)):
        row = store.video_receipt(owner, identifier)
        if row is None: raise HTTPException(404, detail={'code':'INTERVIEW_NOT_FOUND'})
        return row

    return router
