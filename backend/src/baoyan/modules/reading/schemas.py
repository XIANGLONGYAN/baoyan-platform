from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')


class Start(Input):
    request_id:UUID
    source_kind:Literal['file','xhs']
    file_id:UUID|None=None
    task_id:str|None=Field(default=None,max_length=100)
    note_id:str|None=Field(default=None,max_length=100)
    indices:list[int]=Field(default_factory=lambda:[1],min_length=1,max_length=8)

    @model_validator(mode='after')
    def source(self):
        if self.source_kind=='file' and (not self.file_id or self.task_id or self.note_id):raise ValueError('文件来源需file_id')
        if self.source_kind=='xhs' and (not self.task_id or not self.note_id or self.file_id):raise ValueError('笔记来源需task_id/note_id')
        if any(n<1 or n>80 for n in self.indices) or len(set(self.indices))!=len(self.indices):raise ValueError('页图编号需唯一并在1至80间')
        return self


class Recognition(Input):
    transcribed_text:str=Field(max_length=24000)
    uncertainties:list[str]=Field(max_length=20)
    layout_description:str=Field(max_length=1000)


class Unit(Input):
    id:UUID
    index:int
    label:str
    revision:int
    status:Literal['pending','reading','succeeded','failed']
    attempts:int
    text:str
    corrected_text:str|None
    reviewed:bool
    uncertainties:list[str]
    layout_description:str
    error:str|None
    image_ready:bool
    width:int|None
    height:int|None
    tiles:int
    image_sha256:str|None


class Citation(Input):
    unit_id:str
    quote:str=Field(min_length=1,max_length=600)


class Summary(Input):
    body:str=Field(min_length=1,max_length=16000)
    citations:list[Citation]=Field(min_length=1,max_length=30)
    caveats:list[str]=Field(max_length=20)


class Job(Input):
    id:UUID
    request:Start
    title:str
    source_url:str|None
    total_units:int
    revision:int
    status:Literal['queued','running','succeeded','partial','failed','interrupted','cancelled']
    stage:str
    operation:Literal['ocr','summary']
    created_at:str
    updated_at:str
    units:list[Unit]
    summary:Summary|None
    usage:dict[str,int]
    error:str|None
    cancel_requested:bool
    can_resume:bool


class Review(Input):
    expected_revision:int=Field(ge=1)
    corrected_text:str=Field(max_length=24000)
    reviewed:bool=False


class Summarize(Input):
    request_id:UUID
    expected_revision:int=Field(ge=1)
    question:str=Field(default='整理保研相关的时间、要求和准备建议，保留来源与不确定性。',max_length=2000)


class Export(Input):
    request_id:UUID
    expected_revision:int=Field(ge=1)


class FileInfo(Input):
    id:UUID
    title:str
    media_type:str
    total_units:int
    unit_name:str
    supported:bool


class XhsInfo(Input):
    title:str
    source_url:str
    total_units:int
    unit_name:str


class Capabilities(Input):
    ready:bool
    max_units:int=8
    max_source_pixels:int=24000000
    note:str='模型逐图转写，可能误读；保留原图预览、页图编号与人工核对状态，不自动确认学生事实。'
