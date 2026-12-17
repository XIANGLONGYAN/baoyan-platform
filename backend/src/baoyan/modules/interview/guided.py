"""Freeze a student's application and selected resume at interview start."""
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator

from .schemas import Input, Question, Session, SessionSettings
from .store import Conflict, public


class GuidedStart(Input):
    request_id: UUID
    application_id: UUID | None = None
    application_revision: int | None = Field(default=None, ge=1)
    material_id: UUID
    material_revision: int = Field(ge=1)
    goal: Literal['resume', 'full']
    medium: Literal['text', 'video']

    @model_validator(mode='after')
    def application_version(self):
        if (self.application_id is None) != (self.application_revision is None):
            raise ValueError('申请目标和版本必须同时指定')
        return self


class Reanswer(Input):
    text: str = Field(min_length=1, max_length=8000)


def opening(project, document, full):
    target = '、'.join(filter(None, [project.data.school, project.data.department, project.data.program])) if project else ''
    intro = f'针对你申请的{target}，' if target else ''
    lines = [part.strip(' #-*•\t') for part in re.split(r'[\n。；;]', document.body)]
    excerpt = next((line for line in lines if 8 <= len(line) <= 180 and
                    re.search(r'负责|设计|开发|分析|实现|研究了|参与|构建|built|developed|designed',line,re.I)
                    and not re.search(r'@|https?://|\d{7,}',line)), '')
    if excerpt:
        prompt = (f'{intro}你的简历写到“{excerpt}”。' +
                  ('请以这段经历作自我介绍，并说明你的研究动机。' if full else '其中哪一项工作是你亲自完成的？请具体讲讲。'))
    else:
        prompt = intro + ('请结合你这版简历中的一段经历作自我介绍，并说明你的研究动机。' if full else
                          '请从你这版简历中选一个项目，介绍研究问题和你亲自承担的任务。')
    return Question(prompt=prompt, topic='motivation' if full else 'research', purpose='联系所选简历与申请目标',evidence_ids=['M1'])


def create_router(store, materials, applications, owner_dependency):
    router = APIRouter(tags=['interview'])
    @router.post('/guided-sessions', response_model=Session, status_code=201)
    def start(payload: GuidedStart, owner: str=Depends(owner_dependency)):
        try:
            old = store.replay(owner,payload)
            if old: return public(old)
            project = applications.read(owner,payload.application_id) if payload.application_id else None
            if payload.application_id and not project: raise HTTPException(404,detail={'code':'APPLICATION_NOT_FOUND'})
            if project and (project.revision != payload.application_revision or project.data.archived or not project.data.interview_at):
                raise HTTPException(409,detail={'code':'APPLICATION_CONTEXT_CHANGED'})
            doc = materials.read(owner,payload.material_id,payload.material_revision)
            if not doc or doc.kind != 'resume': raise HTTPException(404,detail={'code':'DOCUMENT_NOT_FOUND'})
            if not doc.body.strip() or len(doc.body)>24000: raise HTTPException(422,detail={'code':'INTERVIEW_RESUME_LENGTH'})
            app = None
            if project:
                app = {'id':str(project.id),'revision':project.revision,**project.data.model_dump(mode='json',include={'school','department','program','interview_at'})}
            full = payload.goal == 'full'
            prep = dict(mode='structured' if full else 'quick',goal=payload.goal,medium=payload.medium,application=app)
            settings = SessionSettings(request_id=payload.request_id,material_id=doc.id,max_questions=6 if full else 3,
                                       track='comprehensive' if full else 'research',
                                       medium='voice' if payload.medium=='video' else 'text')
            row, _ = store.create(owner,payload,None,doc.model_dump(mode='json'),preparation=prep,
                                  settings=settings,opening=opening(project,doc,full))
            return public(row)
        except Conflict as error:
            raise HTTPException(409,detail={'code':str(error)}) from None

    @router.post('/sessions/{identifier}/rounds/{number}/reanswer',response_model=Session)
    def reanswer(identifier:UUID, number:int, payload:Reanswer, owner:str=Depends(owner_dependency)):
        text = payload.text.strip()
        if not text: raise HTTPException(422,detail={'code':'ANSWER_REQUIRED'})
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            session = store._read(db,identifier,owner)
            if not session: raise HTTPException(404,detail={'code':'INTERVIEW_NOT_FOUND'})
            row = next((r for r in session['rounds'] if r['number']==number),None)
            if session['status']!='completed' or not row or not row.get('feedback'):
                raise HTTPException(409,detail={'code':'REANSWER_NOT_READY'})
            if row.get('second_answer') not in (None,text):
                raise HTTPException(409,detail={'code':'REANSWER_ALREADY_SAVED'})
            if not row.get('second_answer'):
                row['second_answer']=text
                session['revision']+=1
                store._save(db,session)
            return public(session)
    return router
