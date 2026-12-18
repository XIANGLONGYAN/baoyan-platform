from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field,HttpUrl,field_validator,model_validator
from ..discovery import CandidateRead,SourceSnapshot,Source
from ..intents.schemas import ResearchNote, SavedMatch
from baoyan.modules.profile_intake.context import Evidence
from baoyan.web_sources import DEFAULT_DOMAINS,official_url

PAPER_DOMAINS=DEFAULT_DOMAINS+('arxiv.org','doi.org','crossref.org','openalex.org','semanticscholar.org','dblp.org','orcid.org','pubmed.ncbi.nlm.nih.gov','nature.com','science.org','springer.com','sciencedirect.com','tandfonline.com','sagepub.com','wiley.com','ieee.org','acm.org','cnki.net')

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')

class Start(Input):
    request_id:UUID
    discovery_id:UUID|None=None
    candidate_index:int|None=Field(default=None,ge=0)
    intent_id:UUID|None=None
    profile_revision:int|None=Field(default=None,ge=1)
    paper_urls:list[str]=Field(default_factory=list,max_length=3)
    max_searches:int=Field(default=2,ge=0,le=2)
    max_pages:int=Field(default=4,ge=1,le=4)
    @model_validator(mode='after')
    def target_origin(self):
        discovery = self.discovery_id is not None and self.candidate_index is not None
        if (self.discovery_id is None) != (self.candidate_index is None) or discovery == (self.intent_id is not None):
            raise ValueError('请选择意向导师或完整的历史查找候选')
        return self
    @field_validator('paper_urls')
    @classmethod
    def allowed(cls,urls):
        normalized=[official_url(url,PAPER_DOMAINS) for url in urls]
        if any(u is None for u in normalized):raise ValueError('仅接受院校、科研院所或列明的学术来源链接')
        return list(dict.fromkeys(normalized))

class Quote(Input):
    source_id:str
    quote:str=Field(min_length=1,max_length=600)

class Paper(Input):
    id:str
    title:str=Field(min_length=1,max_length=500)
    title_evidence:Quote
    author_evidence:Quote|None
    published_year:int|None=Field(ge=1900,le=2200)
    date_evidence:Quote|None
    content_level:Literal['metadata','abstract','excerpt']
    content_evidence:list[Quote]=Field(max_length=3)
    fit_note:str=Field(max_length=1800)
    profile_fact_ids:list[str]=Field(max_length=12)
    unknowns:list[str]=Field(max_length=12)
    article_url:str=''
    download_url:str=''

class ProjectLead(Input):
    title: str=Field(min_length=1,max_length=500)
    evidence: Quote
    period: str=Field(default='',max_length=100)
    fit_note: str=Field(default='',max_length=1000)

class ResearchResult(Input):
    papers:list[Paper]=Field(max_length=6)
    gaps:list[str]=Field(max_length=15)
    projects:list[ProjectLead]=Field(default_factory=list,max_length=5)

class IntentSnapshot(Input):
    revision:int
    matches:list[SavedMatch]=Field(default_factory=list)
    identity_changed:bool=False
    my_reason:str=''
    research:str
    notes:list[ResearchNote]
    contact_email:str

class Job(Input):
    id:UUID
    request:Start
    status:Literal['queued','running','succeeded','partial','failed','interrupted','cancelled']
    stage:str
    created_at:str
    updated_at:str
    target:CandidateRead
    intent_snapshot:IntentSnapshot|None=None
    projects:list[ProjectLead]=Field(default_factory=list)
    profile_hash:str
    lookback_start:str
    sources:list[Source]
    profile_facts:list[Evidence]
    papers:list[Paper]
    gaps:list[str]
    warnings:list[str]
    usage:dict[str,int]
    error:str|None
    cancel_requested:bool
    can_resume:bool

class Generate(Input):
    request_id:UUID
    match_index:int|None=Field(default=None,ge=0,strict=True)
    use_my_reason:bool=False
    use_profile:bool=True
    use_research:bool=False
    project_ids:list[int]=Field(default_factory=list,max_length=5)
    project_signatures:list[str]=Field(default_factory=list,max_length=5)
    note_ids:list[int]=Field(default_factory=list,max_length=5)
    profile_revision:int|None=Field(default=None,ge=1)
    paper_ids:list[str]=Field(default_factory=list,max_length=3)
    reading_paper_ids:list[str]=Field(default_factory=list,max_length=3)
    attachment_ids:list[UUID]=Field(default_factory=list,max_length=3)
    requirements:str=Field(default='',max_length=3000)
    language:Literal['zh','en']='zh'
    target_confirmed:Literal[True]
    paper_author_confirmed:bool=False
    @field_validator('project_ids','note_ids')
    @classmethod
    def valid_selection(cls,ids):
        if len(set(ids))!=len(ids) or any(x<0 for x in ids):raise ValueError('请勿重复选择或提交无效编号')
        return ids
    @field_validator('paper_ids')
    @classmethod
    def distinct(cls,ids):
        if len(set(ids))!=len(ids):raise ValueError('论文编号不可重复')
        return ids
    @model_validator(mode='after')
    def confirm_projects(self):
        if len(self.project_signatures)!=len(self.project_ids):
            raise ValueError('请确认所选项目依据')
        return self

class Adopt(Input):
    request_id:UUID
    material_id:UUID
    material_revision:int=Field(ge=1)
    project_id:UUID|None=None
    expected_revision:int|None=Field(default=None,ge=1)
    confirmed:Literal[True]
    @model_validator(mode='after')
    def version(self):
        if bool(self.project_id)!=bool(self.expected_revision):raise ValueError('现有项目必须提供当前版本')
        return self

class History(Input):
    id:UUID
    target_name:str
    school:str
    profile_revision:int|None=None
    status:str
    created_at:str

class Capabilities(Input):
    ready:bool
    note:str='检索公开论文线索；作者身份、内容层级和时效须本人核对。只生成草稿，不发送邮件。'


class ReadingNote(Input):
    paper_id:str
    revision:int=0
    reflection:str=''
    model_summary:str=''
    file_id:UUID|None=None
    text_truncated:bool=False

class ReadingWrite(Input):
    expected_revision:int=Field(ge=0)
    reflection:str=Field(max_length=10000)

class ReadingSummary(Input):
    request_id:UUID
    expected_revision:int=Field(ge=0)
    file_id:UUID
    paper_confirmed:Literal[True]

class PaperSummary(Input):
    summary:str=Field(min_length=1,max_length=8000)
