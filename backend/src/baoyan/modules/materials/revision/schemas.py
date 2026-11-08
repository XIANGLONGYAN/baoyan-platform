from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field,model_validator
from ...profile_intake.context import Evidence
from ..schemas import Short,DocumentRead

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')

class Start(Input):
    request_id:UUID
    document_id:UUID
    document_revision:int=Field(ge=1)
    profile_revision:int=Field(ge=1)
    requirements:str=Field(default='',max_length=4000)
    block_ids:list[int]=Field(default_factory=list,max_length=30)
    language:Literal['zh','en']='zh'
    @model_validator(mode='after')
    def selected_blocks(self):
        if any(i<1 or i>160 for i in self.block_ids) or len(set(self.block_ids))!=len(self.block_ids):raise ValueError('条目编号须在1至160且不重复')
        return self

class Block(Input):
    id:int
    text:str
    section:str

class Basis(Input):
    evidence_id:str
    quote:str=Field(min_length=1,max_length=600)

class Proposal(Input):
    block_id:int=Field(ge=1)
    replacement:str=Field(min_length=1,max_length=4000)
    reason:str=Field(min_length=1,max_length=1200)
    basis:list[Basis]=Field(min_length=1,max_length=8)
    questions:list[str]=Field(max_length=8)

class Analysis(Input):
    suggestions:list[Proposal]=Field(max_length=12)
    questions:list[str]=Field(max_length=15)

class Suggestion(Proposal):
    id:UUID
    before:str
    decision:Literal['pending','accepted','rejected']='pending'
    edited_replacement:str|None=None
    warnings:list[str]=Field(default_factory=list)

class Choice(Input):
    expected_revision:int=Field(ge=1)
    decision:Literal['pending','accepted','rejected']
    edited_replacement:str|None=Field(default=None,max_length=4000)
    facts_confirmed:bool=False

class Apply(Input):
    request_id:UUID
    expected_revision:int=Field(ge=1)
    mode:Literal['new_version','copy']='new_version'
    title:Short
    facts_confirmed:Literal[True]

class Job(Input):
    id:UUID
    request:Start
    revision:int
    status:Literal['queued','running','succeeded','partial','failed','interrupted','cancelled']
    stage:str
    created_at:str
    updated_at:str
    title:str
    original_body:str
    profile_hash:str
    source_reviewed:bool
    blocks:list[Block]
    evidence:list[Evidence]
    suggestions:list[Suggestion]
    questions:list[str]
    usage:dict[str,int]
    error:str|None
    cancel_requested:bool
    can_resume:bool

class History(Input):
    id:UUID
    title:str
    source_revision:int
    revision:int
    status:str
    created_at:str

class Segment(Input):
    kind:Literal['same','removed','added']
    text:str

class Preview(Input):
    body:str
    accepted_ids:list[UUID]
    manual_ids:list[UUID]
    diffs:dict[str,list[Segment]]

class Import(Input):
    request_id:UUID
    file_id:UUID
    title:Short

class SourceInfo(Input):
    document:DocumentRead
    blocks:list[Block]
