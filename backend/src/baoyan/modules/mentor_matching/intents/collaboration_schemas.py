"""Public contracts for evidence-bound coauthorship snapshots."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..discovery import Source

class NetworkConfirm(BaseModel):
    model_config=ConfigDict(extra='forbid')
    decision:Literal['confirm','reject','unsure']
    author_id:str|None=None
    @model_validator(mode='after')
    def candidate(self):
        if self.decision=='confirm' and not self.author_id:
            raise ValueError('确认导师身份需要选择一位候选作者')
        return self

class NetworkStart(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id:UUID
    expected_revision:int=Field(ge=1)
    year_start:int=Field(default_factory=lambda:datetime.now(timezone.utc).year-4,ge=1900,le=2200)
    year_end:int=Field(default_factory=lambda:datetime.now(timezone.utc).year,ge=1900,le=2200)
    max_works:int=Field(default=50,ge=5,le=100)
    @model_validator(mode='after')
    def years(self):
        if self.year_start>self.year_end or self.year_end>datetime.now(timezone.utc).year or self.year_end-self.year_start>20:
            raise ValueError('请选择过去20年内的有效年份范围')
        return self

class NetworkPaper(BaseModel):
    id:str
    title:str
    year:int|None=None
    doi:str|None=None
    url:str
    author_count:int
    authors_truncated:bool=False

class Collaborator(BaseModel):
    id:str
    name:str
    url:str
    shared_papers:int
    paper_ids:list[str]
    institutions:list[str]
    affiliation_relation:Literal['same_institution','different_institution','mixed','unknown']

class NetworkIdentity(BaseModel):
    author_id:str
    name:str
    url:str
    orcid:str|None=None
    evidence:list[dict[str,str]]

class CandidateAuthorship(BaseModel):
    name:str|None=None
    id:str|None=None
    institutions:list[str]=Field(default_factory=list)

class CandidateWork(BaseModel):
    id:str
    title:str
    year:int|None=None
    doi:str|None=None
    url:str
    authors:list[str]=Field(default_factory=list)
    institutions:list[str]=Field(default_factory=list)
    authorships:list[CandidateAuthorship]=Field(default_factory=list)

class NetworkCandidate(BaseModel):
    id:str
    name:str
    url:str
    orcid:str|None=None
    institutions:list[str]=Field(default_factory=list)
    works:list[CandidateWork]=Field(default_factory=list)
    match_points:list[str]=Field(default_factory=list)
    concerns:list[str]=Field(default_factory=list)

class NetworkResult(BaseModel):
    identity:NetworkIdentity|None=None
    identity_candidates:list[NetworkCandidate]=Field(default_factory=list)
    outcome:Literal['complete','partial','no_works','identity_unconfirmed','identity_conflict','source_incomplete','cancelled','failed','interrupted']|None=None
    identity_reason:str|None=None
    user_decision:Literal['confirmed','rejected','unsure']|None=None
    user_author_id:str|None=None
    papers:list[NetworkPaper]=Field(default_factory=list)
    collaborators:list[Collaborator]=Field(default_factory=list)
    collaborators_total:int=0
    indexed_works:int=0
    sampled_works:int=0
    has_more:bool=False
    warnings:list[str]=Field(default_factory=list)

class NetworkJob(BaseModel):
    id:UUID
    intent_id:UUID
    intent_revision:int
    request:NetworkStart
    target:dict[str,str]
    status:Literal['queued','running','succeeded','partial','failed','interrupted','cancelled']
    stage:str
    created_at:str
    updated_at:str
    result:NetworkResult
    sources:list[Source]
    usage:dict[str,int]
    error:str|None=None
    cancel_requested:bool=False
    can_resume:bool=False
