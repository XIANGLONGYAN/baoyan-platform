"""User-confirmed search meanings and defaults, isolated from inferred preferences."""
import re
import asyncio
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from .institution_check import InstitutionCandidate,institution_expression,resolve_institution,clarify_institution_expression


class SearchMemory(BaseModel):
    term_meanings: dict[str, str] = Field(default_factory=dict)
    time_ranges: dict[str, str] = Field(default_factory=dict)
    institutions: dict[str, str] = Field(default_factory=dict)


class SearchMemoryConfirmation(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    kind: Literal['term', 'time_range', 'institution']
    key: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=130)


class SearchPreparationRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    question: str=Field(min_length=1,max_length=1000)
    model_choice: Literal['configured','deepseek-flash','gpt-6.2-sol']='configured'


class SearchPreparation(BaseModel):
    memory: SearchMemory
    institution: InstitutionCandidate | None=None
    institution_needed: bool=False
    lookup_error: str | None=None
    clarification: str | None=None


@contextmanager
def database(path):
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS search_confirmations(
            owner TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
            value TEXT NOT NULL, confirmed_at TEXT NOT NULL,
            PRIMARY KEY(owner,kind,key))''')
        db.execute('''CREATE TABLE IF NOT EXISTS institution_candidates(
            owner TEXT NOT NULL, key TEXT NOT NULL, canonical TEXT NOT NULL,
            source_url TEXT NOT NULL, checked_at TEXT NOT NULL, PRIMARY KEY(owner,key))''')
        yield db


def read_memory(path, owner):
    result=SearchMemory()
    with database(path) as db:
        for kind,key,value in db.execute('SELECT kind,key,value FROM search_confirmations WHERE owner=?',(owner,)):
            {'term':result.term_meanings,'time_range':result.time_ranges,'institution':result.institutions}[kind][key]=value
    return result


def install(router, path, owner_dependency):
    @router.get('/experience-search-memory', response_model=SearchMemory)
    def read(owner: str=Depends(owner_dependency)):
        return read_memory(path,owner)

    @router.post('/experience-prepare',response_model=SearchPreparation)
    async def prepare(payload: SearchPreparationRequest,owner: str=Depends(owner_dependency)):
        from .experience_sessions import experience_platforms

        platforms = experience_platforms(payload.question)
        memory=await asyncio.to_thread(read_memory,path,owner)
        key=institution_expression(payload.question)
        if key and key in memory.institutions:return SearchPreparation(memory=memory)
        if not key or 'official' not in platforms:
            try:
                clarification=await asyncio.wait_for(clarify_institution_expression(payload.question,payload.model_choice),timeout=30)
            except Exception:
                return SearchPreparation(memory=memory,lookup_error='INTENT_CHECK_UNAVAILABLE')
            if clarification:return SearchPreparation(memory=memory,clarification=clarification)
            return SearchPreparation(memory=memory)
        try:
            candidate=await asyncio.wait_for(resolve_institution(payload.question,payload.model_choice),timeout=95)
        except Exception:
            return SearchPreparation(memory=memory,institution_needed=True,lookup_error='OFFICIAL_LOOKUP_UNAVAILABLE')
        if candidate is None:return SearchPreparation(memory=memory,institution_needed=True,lookup_error='OFFICIAL_INSTITUTION_UNCONFIRMED')
        canonical=candidate.school+' '+candidate.department
        with database(path) as db:
            db.execute('INSERT OR REPLACE INTO institution_candidates VALUES(?,?,?,?,?)',(owner,key,canonical,candidate.source_url,datetime.now(timezone.utc).isoformat()))
        return SearchPreparation(memory=memory,institution=candidate,institution_needed=True)

    @router.post('/experience-search-memory', response_model=SearchMemory)
    def confirm(payload: SearchMemoryConfirmation, owner: str=Depends(owner_dependency)):
        if payload.kind=='term':
            valid=payload.key in ('面经','bg')
        elif payload.kind=='time_range':
            valid=payload.key=='预推免:面试经验' and payload.value in ('近两年','近五年','不限年份')
        else:
            with database(path) as db:
                row=db.execute('SELECT canonical FROM institution_candidates WHERE owner=? AND key=?',(owner,payload.key)).fetchone()
            valid=bool(row and row[0]==payload.value)
        if not valid:
            raise HTTPException(422,detail={'code':'SEARCH_MEMORY_CONFIRMATION_INVALID'})
        with database(path) as db:
            db.execute('INSERT OR REPLACE INTO search_confirmations VALUES(?,?,?,?,?)',
                (owner,payload.kind,payload.key,payload.value,datetime.now(timezone.utc).isoformat()))
        return read_memory(path,owner)


def apply_memory(text, memory, *, default_time=False):
    # Keep raw questions in the round history. This derived text only prepares model input.
    for expression,canonical in sorted(memory.get('institutions',{}).items(),key=lambda row:-len(row[0])):
        text=text.replace(expression,canonical)
    for term,meaning in memory.get('term_meanings',{}).items():
        if term=='bg':text=re.sub(r'(?<![A-Za-z])bg(?![A-Za-z])',lambda _:meaning,text,flags=re.I)
        else:text=text.replace(term,meaning)
    explicit_time=re.search(r'20\d{2}|(?:近|最近|过去).{0,5}年|今年|去年|前年|历年|往年|不限.{0,3}(?:时间|年份)',text)
    if default_time and not explicit_time and '预推免' in text and '面试经验' in text:
        value=memory.get('time_ranges',{}).get('预推免:面试经验')
        if value:
            text+=' '+value
    return text
