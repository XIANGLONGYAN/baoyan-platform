"""Authentic 点点 supplement to one user's confirmed mentor search."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import time
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from baoyan.web_sources import WebError


class Reference(BaseModel):
    title: str
    url: str
    read_status: Literal['source_link','readable'] = 'source_link'
    index: int | None = None


class Result(BaseModel):
    status: Literal['not_started', 'running', 'ready', 'unavailable']
    question: str
    answer: str = ''
    references: list[Reference] = Field(default_factory=list)
    reason: str = ''
    auto_search: bool = False
    authorization_url: str | None = None


def eligible_turn(state, data):
    if state != 'completed' or 'xiaohongshu' not in data.get('platform_status', {}):
        return False
    content = [goal.get('content', {}).get('value') for goal in data.get('scope', {}).get('goals', [])]
    text = ' '.join(str(x or '') for x in [data.get('raw_question'), *content])
    return bool(re.search('导师|教师|教授|师资|课题组', text) and re.search('推荐|匹配|名单|选|适合|哪些|找|方向', text))


def question_for(data):
    from . import diandian
    from .public_terms import public_terms
    terms = []
    for goal in data.get('scope', {}).get('goals', []):
        for key in ('school', 'department', 'direction', 'stage', 'content', 'focus', 'time_range', 'exclusions'):
            field = goal.get(key, {})
            value = field.get('value')
            if isinstance(value, str) and value and field.get('status') in ('explicit', 'confirmed', 'official_verified'):
                terms.append(value)
    return diandian.build_question(public_terms(data['raw_question']),
                                   list(dict.fromkeys(map(public_terms, terms))), [], '')



def answer_references(record, sources):
    from .diandian import citation_url
    read_urls = {s.url for s in sources}
    results = {}
    for ref in record.get('references',[]):
        url = citation_url(ref.get('url')) or citation_url(ref.get('canonical_url'))
        if not url or not ref.get('title'):
            continue
        verified = url in read_urls or ref.get('canonical_url') in read_urls
        index=ref.get('index')
        results[url] = Reference(title=ref['title'],url=url,read_status='readable' if verified else 'source_link',
                                 index=index if isinstance(index,int) and index>0 else None)
    return list(results.values())


async def cited_answer(record):
    from . import diandian
    try:
        sources = await asyncio.wait_for(diandian.collect_sources(record),timeout=12)
    except (WebError,TimeoutError,OSError):
        sources = []
    references = answer_references(record,sources)
    if not references or not record.get('answer','').strip():
        raise WebError('DIANDIAN_REFERENCES_MISSING')
    return record['answer'],references


def prepare_main(db):
    db.execute("""CREATE TABLE IF NOT EXISTS diandian_workflow_queries(
        owner TEXT NOT NULL, task TEXT NOT NULL, turn TEXT NOT NULL, question TEXT NOT NULL,
        token TEXT NOT NULL, updated REAL NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(owner,task,turn,question))""")


def main_receipt(db, identity, question=None):
    prepare_main(db)
    if question is None:
        row=db.execute('SELECT body,updated FROM diandian_workflow_queries WHERE owner=? AND task=? AND turn=? ORDER BY updated DESC LIMIT 1',
                       identity).fetchone()
    else:
        row=db.execute('SELECT body,updated FROM diandian_workflow_queries WHERE owner=? AND task=? AND turn=? AND question=?',
                       (*identity,question)).fetchone()
    if not row:
        return None
    result=Result.model_validate_json(row['body'])
    if result.status=='running' and time.time()-row['updated']>180:
        result.status='unavailable'
        result.reason='DIANDIAN_TIMEOUT'
    return result


async def query_for_workflow(owner,task,turn,question,*,store,retry=False):
    """Run the exact planned question in the owner's authorized profile once per turn."""
    from . import diandian
    owner=str(owner)
    identity=(owner,str(task),str(turn))
    row=store.turn(*identity)
    if row['state']=='cancelled':
        raise HTTPException(409,detail={'code':'SEARCH_TURN_REPLACED'})
    if not isinstance(question,str) or not question.strip():
        raise ValueError('Missing planned Diandian question')
    authorization_url=('/web-api/local-preview/diandian/authorize'
                       if os.environ.get('BAOYAN_LOCAL_DIANDIAN_OWNER')==owner else None)
    root=Path(os.environ.get('XHS_DIANDIAN_PROFILE_ROOT') or store.path.parent/'diandian-profiles')
    token=uuid4().hex
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=main_receipt(db,identity,question)
        if previous is not None and not (retry and previous.status=='unavailable'):
            return previous.model_dump()
        result=Result(status='running',question=question,authorization_url=authorization_url)
        db.execute('INSERT OR REPLACE INTO diandian_workflow_queries VALUES(?,?,?,?,?,?,?)',
                   (*identity,question,token,time.time(),result.model_dump_json()))
    try:
        async with asyncio.timeout(150):
            # A manual search from the authenticated local preview can use a
            # confirmed window. Scheduled collection still runs independently.
            use_window = retry or bool(authorization_url and await diandian.authorization_state(root, owner))
            marker=diandian.USE_AUTH_WINDOW.set(use_window)
            try:
                record=await diandian.search(root,owner,question)
            finally:
                diandian.USE_AUTH_WINDOW.reset(marker)
        result.answer,result.references=await cited_answer(record)
        result.status='ready'
    except (WebError, TimeoutError, OSError, asyncio.CancelledError) as error:
        result.status='unavailable'
        code=getattr(error,'code','')
        result.reason=(code if re.fullmatch(r'DIANDIAN_[A-Z_]+',code) else
                       'DIANDIAN_TIMEOUT' if isinstance(error,(TimeoutError,asyncio.CancelledError)) else 'DIANDIAN_BROWSER_UNAVAILABLE')
        if isinstance(error,asyncio.CancelledError):
            raise
    finally:
        if result.status=='running':
            result.status='unavailable'
            result.reason='DIANDIAN_BROWSER_UNAVAILABLE'
        with store.db() as db:
            db.execute('UPDATE diandian_workflow_queries SET updated=?,body=? WHERE owner=? AND task=? AND turn=? AND question=? AND token=?',
                       (time.time(),result.model_dump_json(),*identity,question,token))
    return result.model_dump()


def install(router, store, owner_dependency, retry_workflow=None):
    def prepare(db):
        db.execute("""CREATE TABLE IF NOT EXISTS diandian_turns(
            owner TEXT NOT NULL, task TEXT NOT NULL, turn TEXT NOT NULL, profile TEXT NOT NULL,
            token TEXT NOT NULL, updated REAL NOT NULL, body TEXT NOT NULL, PRIMARY KEY(owner,task,turn))""")

    def load(owner, task, turn):
        row = store.turn(owner, task, turn)
        data = json.loads(row['data'])
        with store.db() as db:
            latest=main_receipt(db,(str(owner),str(task),str(turn)))
        if not latest and not eligible_turn(row['state'], data):
            raise HTTPException(409, detail={'code':'DIANDIAN_TURN_NOT_ELIGIBLE'})
        return data

    def current(db, identity, profile, query):
        from . import diandian
        row = db.execute('SELECT body,updated FROM diandian_turns WHERE owner=? AND task=? AND turn=?',identity).fetchone()
        previous = db.execute('SELECT body,updated FROM diandian_turns WHERE owner=? AND profile=? ORDER BY updated DESC LIMIT 1',
                              (identity[0], str(profile))).fetchone()
        result = Result.model_validate_json(row['body']) if row else Result(status='not_started',question=query)
        result.question = query
        if result.status == 'running' and time.time()-row['updated'] > 180:
            result = Result(status='unavailable', question=query, reason='DIANDIAN_TIMEOUT')
        connection = json.loads(previous['body']) if previous and time.time()-previous['updated'] < 86400 else {}
        if not row and connection.get('reason') == 'DIANDIAN_LOGIN_REQUIRED':
            # Authentication is profile-scoped. An answer or references are never shared between turns.
            result.reason = 'DIANDIAN_LOGIN_REQUIRED'
        result.auto_search = diandian.enabled() and connection.get('status') == 'ready'
        result.authorization_url = ('/web-api/local-preview/diandian/authorize'
                                    if os.environ.get('BAOYAN_LOCAL_DIANDIAN_OWNER') == identity[0] else None)
        return result

    def params(owner, task, turn):
        data = load(owner, task, turn)
        root = Path(os.environ.get('XHS_DIANDIAN_PROFILE_ROOT') or store.path.parent / 'diandian-profiles')
        return (owner,str(task),str(turn)), root, root / hashlib.sha256(owner.encode()).hexdigest(), data

    route = '/workflow/tasks/{task}/turns/{turn}/diandian'

    @router.get(route, response_model=Result)
    def inspect(task: UUID, turn: UUID, owner: str=Depends(owner_dependency)):
        identity,_,profile,data = params(owner,task,turn)
        query = data['raw_question']
        with store.db() as db:
            prepare(db)
            return main_receipt(db,identity) or current(db,identity,profile,query)

    @router.post(route, response_model=Result)
    async def search(task: UUID, turn: UUID, retry: bool=False, owner: str=Depends(owner_dependency)):
        from . import diandian
        identity,root,profile,data = params(owner,task,turn)
        query = data['raw_question']
        token = uuid4().hex
        with store.db() as db:
            prepare(db)
            db.execute('BEGIN IMMEDIATE')
            existing=main_receipt(db,identity)
            if existing is not None:
                return existing
            result = current(db,identity,profile,query)
            if result.status != 'not_started' and not (retry and result.status=='unavailable'):
                return result
            result = Result(status='running',question=query,authorization_url=result.authorization_url)
            db.execute('INSERT OR REPLACE INTO diandian_turns VALUES(?,?,?,?,?,?,?)',
                       (*identity,str(profile),token,time.time(),result.model_dump_json()))
        try:
            async with asyncio.timeout(150):
                record = await diandian.search(root,owner,question_for(data))
            result.answer,result.references=await cited_answer(record)
            result.status = 'ready'
        except (WebError, TimeoutError, OSError) as error:
            result.status = 'unavailable'
            code = getattr(error, 'code', '')
            result.reason = (code if re.fullmatch(r'DIANDIAN_[A-Z_]+', code)
                             else 'DIANDIAN_TIMEOUT' if isinstance(error,TimeoutError) else 'DIANDIAN_BROWSER_UNAVAILABLE')
        with store.db() as db:
            db.execute('UPDATE diandian_turns SET updated=?,body=? WHERE owner=? AND task=? AND turn=? AND token=?',
                       (time.time(),result.model_dump_json(),*identity,token))
            return current(db,identity,profile,query)

    if retry_workflow is not None:
        from .workflow_models import TurnView

        @router.post(route+'/retry',response_model=TurnView)
        async def retry_main(task: UUID, turn: UUID, owner: str=Depends(owner_dependency)):
            return await retry_workflow(owner,task,turn)


def install_local_authorization(app, owner_dependency, owner, origin, profile_root):
    """Register only on the authenticated loopback preview, using its own account dependency."""
    from fastapi import Request
    from urllib.parse import urlsplit
    from .diandian import open_authorization

    if urlsplit(origin).hostname not in ('127.0.0.1','localhost','::1'):
        raise ValueError('Local authorization requires a loopback origin')

    @app.post('/web-api/local-preview/diandian/authorize')
    async def authorize(request:Request,user=Depends(owner_dependency)):
        if str(getattr(user,'id',user))!=str(owner) or request.headers.get('origin')!=origin or request.headers.get('X-Workspace-Client')!='web':
            raise HTTPException(403)
        try:
            return {'status':await open_authorization(
                profile_root, str(owner), on_confirmed_close=getattr(app.state, 'resume_xhs_watches', None))}
        except WebError as error:
            raise HTTPException(409 if error.code=='DIANDIAN_BUSY' else 503,detail={'code':error.code}) from None
