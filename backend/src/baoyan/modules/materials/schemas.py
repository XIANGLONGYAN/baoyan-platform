from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from ..profile_intake.context import Evidence
from .resume.model import ResumeContent, TemplateId
from .forms.schemas import FormContent
from .ppt.model import PptContent, TemplateId as PptTemplateId

Kind = Literal['resume', 'statement', 'introduction', 'research_plan', 'outreach', 'recommender_brief', 'presentation', 'custom', 'application_form', 'submission_package']
KINDS = {'resume': '学术简历', 'statement': '个人陈述', 'introduction': '自我介绍',
         'research_plan': '研究计划', 'outreach': '套磁邮件', 'recommender_brief': '推荐人事实提纲', 'presentation': '介绍与答辩提纲', 'custom': '智能材料', 'application_form': '申请表', 'submission_package': '提交文件包'}
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(max_length=40000)]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class FileRead(Input):
    id: UUID
    folder_id: UUID | None = None
    filename: str
    media_type: str
    bytes: int
    sha256: str
    created_at: str
    updated_at: str | None = None
    text: str
    parse_warning: str | None = None
    category: Literal['award_certificate', 'transcript', 'language_score', 'resume', 'other'] = 'other'
    width: int | None = None
    height: int | None = None
    # Derived from current_resumes on every read; never stored in the file body.
    current_resume: bool = False


class CurrentResumeWrite(Input):
    file_id: UUID


class DocumentWrite(Input):
    kind: Kind
    title: Short
    body: Body = ''
    folder_id: UUID | None = None


class EditWrite(Input):
    expected_revision: int = Field(ge=1)
    title: Short | None = None
    body: Body | None = None
    reviewed: bool | None = None
    folder_id: UUID | None = None


class GenerateWrite(Input):
    kind: Kind
    folder_id: UUID | None = None
    profile_revision: int | None = Field(default=None, ge=1)
    request_id: UUID
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=3)
    requirements: str = Field(default='', max_length=6000)
    language: Literal['zh', 'en'] = 'zh'

    @model_validator(mode='after')
    def require_profile_for_materials(self):
        if self.profile_revision is None and self.kind != 'outreach':
            raise ValueError('此类材料需要已确认的个人资料')
        return self


class Generated(Input):
    title: Short
    body: Annotated[str, StringConstraints(min_length=1, max_length=40000)]
    evidence_ids: list[str] = Field(max_length=100)
    missing_information: list[str] = Field(max_length=25)


class MentorContext(Input):
    preparation_id:UUID
    discovery_id:UUID|None=None
    candidate_index:int|None=None
    intent_id:UUID|None=None
    mentor_name:str
    school:str
    paper_ids:list[str]
    source_refs:list[str]
    verification:Literal['user_attested']='user_attested'


class FileOrigin(Input):
    file_id:UUID
    filename:str
    sha256:str
    warning:str|None=None


class RevisionContext(Input):
    review_id:UUID
    source_document_id:UUID
    source_revision:int
    choice_revision:int
    accepted_ids:list[str]
    manual_ids:list[str]
    mode:Literal['new_version','copy']


class CopyWrite(Input):
    request_id: UUID
    source_revision: int = Field(ge=1)
    title: Short
    target: str = Field(default='', max_length=2000)
    purpose: Literal['target', 'short', 'long', 'translation', 'general'] = 'target'


class CopyContext(Input):
    source_document_id: UUID
    source_revision: int
    source_title: str
    target: str
    purpose: Literal['target', 'short', 'long', 'translation', 'general']


class DocumentRead(Input):
    id: UUID
    folder_id: UUID | None = None
    kind: Kind
    title: str
    body: str
    revision: int
    created_at: str
    updated_at: str
    reviewed: bool
    application_id: UUID | None = None
    profile_revision: int | None = None
    profile_hash: str | None = None
    requirements: str = ''
    language: str = 'zh'
    evidence: list[Evidence] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    model: str | None = None
    mentor_context:MentorContext|None=None
    file_origin:FileOrigin|None=None
    revision_context:RevisionContext|None=None
    copy_context: CopyContext | None = None
    generation_version: str = 'materials.v1'
    usage: dict[str, int] = Field(default_factory=dict)
    # Structured resume of this revision (kind `resume` only); `body` is then its derived text.
    # Stored in resume_contents, never in the document JSON. None means a text document.
    content: ResumeContent | None = None
    template: TemplateId | PptTemplateId | None = None
    ppt_content: PptContent | None = None
    form: FormContent | None = None
    submission_plan_id: UUID | None = None


class DocumentSummary(Input):
    id: UUID
    folder_id: UUID | None = None
    kind: Kind
    title: str
    revision: int
    updated_at: str
    reviewed: bool
    application_id: UUID | None = None
    profile_revision: int | None = None
    # Template of a structured resume or PPT revision; None for text documents.
    template: TemplateId | PptTemplateId | None = None


class Capabilities(Input):
    generation_ready: bool
    kinds: dict[str, str]
    upload_limit_bytes: int
    file_formats: list[str]
    export_formats: list[str]


class PackageItem(Input):
    source: Literal['document', 'file']
    id: UUID
    revision: int | None = Field(default=None, ge=1)
    format: Literal['md', 'txt', 'docx', 'pdf', 'pptx'] = 'pdf'
    sha256: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')

    @model_validator(mode='after')
    def pinned_source(self):
        if self.source == 'document' and (self.revision is None or self.sha256 is not None):
            raise ValueError('材料必须指定保存版本')
        if self.source == 'file' and (self.sha256 is None or self.revision is not None):
            raise ValueError('原文件必须指定校验值')
        return self


class PackageWrite(Input):
    request_id: UUID
    title: Short
    target: str = Field(default='', max_length=2000)
    items: list[PackageItem] = Field(min_length=1, max_length=30)
    confirmed: Literal[True]

    @model_validator(mode='after')
    def unique_sources(self):
        keys = [(item.source, item.id, item.revision, item.format if item.source == 'document' else '') for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError('请移除重复条目')
        return self


class PackageEntry(Input):
    source: Literal['document', 'file']
    id: UUID
    revision: int | None = None
    title: str
    path: str
    sha256: str
    bytes: int
    reviewed: bool | None = None
    profile_revision: int | None = None
    profile_hash: str | None = None
    snapshot_path: str | None = None
    snapshot_sha256: str | None = None


class PackageRead(Input):
    id: UUID
    schema_version: Literal['materials.package.v1'] = 'materials.package.v1'
    title: str
    target: str
    created_at: str
    entries: list[PackageEntry]
    warnings: list[str]
    bytes: int
    sha256: str
    user_confirmed_selection: Literal[True] = True


class PdfPreview(Input):
    document_id: UUID
    revision: int
    page: int
    page_count: int
    image: str
