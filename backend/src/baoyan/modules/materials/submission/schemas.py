from typing import Literal
from uuid import UUID
from pydantic import Field, model_validator
from ..schemas import Input, Short

class RequirementsWrite(Input):
    request_id: UUID
    expected_revision: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=12000)

class RequirementsResult(Input):
    items: list[Short] = Field(min_length=1, max_length=40)

class MaterialLinkWrite(Input):
    request_id: UUID
    application_id: UUID
    document_id: UUID
    item_id: UUID | None = None
    revision: int = Field(ge=1)

class SubmissionCopyWrite(Input):
    request_id: UUID
    application_id: UUID
    source_revision: int = Field(ge=1)
    title: Short

class SubmissionPlanWrite(Input):
    request_id: UUID
    instruction: str = Field(default='', max_length=2000)
    requirements: str = Field(default='', max_length=12000)
    application_id: UUID | None = None

class SubmissionSelection(Input):
    source: Literal['document', 'file', 'awards_summary']
    id: UUID | None = None
    revision: int | None = Field(default=None, ge=1)
    name: Short
    format: Literal['pdf', 'docx', 'pptx', 'original'] = 'pdf'

    @model_validator(mode='after')
    def reference(self):
        if self.source == 'awards_summary':
            if self.id or self.revision or self.format != 'pdf':
                raise ValueError('汇总表由履历生成 PDF')
        elif self.id is None:
            raise ValueError('缺少材料编号')
        if self.source == 'document' and (not self.revision or self.format == 'original'):
            raise ValueError('材料须固定版本和导出格式')
        if self.source == 'file' and self.revision is not None:
            raise ValueError('文件无版本号')
        return self

class SubmissionModelPlan(Input):
    entries: list[SubmissionSelection] = Field(max_length=40)
    missing: list[Short] = Field(default_factory=list, max_length=40)
    format: Literal['pdf', 'zip'] = 'zip'
    max_bytes: int = Field(default=20*1024*1024, ge=1024, le=40*1024*1024)

class SubmissionPlanRead(SubmissionModelPlan):
    id: UUID
    application_id: UUID | None = None
    application_revision: int = 0
    profile_revision: int | None = None
    created_at: str
    requirements: str
    file_hashes: dict[str, str] = Field(default_factory=dict)

class SubmissionExportWrite(Input):
    request_id: UUID
    plan_id: UUID
    format: Literal['pdf', 'zip'] | None = None
    max_bytes: int | None = Field(default=None, ge=1024, le=40*1024*1024)

class SubmissionExportRead(Input):
    id: UUID
    application_id: UUID | None = None
    plan_id: UUID
    created_at: str
    filename: str
    format: Literal['pdf', 'zip']
    bytes: int
    sha256: str
    included: list[str]
    missing: list[str]


class SubmissionDocumentWrite(Input):
    request_id: UUID
    plan_id: UUID
    title: Short = '提交文件包'
    expected_revision: int | None = Field(default=None, ge=1)
    entries: list[SubmissionSelection] | None = Field(default=None, max_length=40)
    format: Literal['pdf', 'zip'] | None = None
