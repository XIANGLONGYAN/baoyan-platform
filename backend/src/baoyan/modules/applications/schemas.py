from typing import Annotated, Literal
from uuid import UUID
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, model_validator, field_validator

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Stage = Literal['planning', 'preparing', 'submitted', 'interview', 'waitlist', 'offer', 'rejected', 'withdrawn']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ChecklistItem(Input):
    id: UUID
    title: Short
    done: bool = False
    material_id: UUID | None = None
    material_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def valid_reference(self):
        if self.material_revision is not None and self.material_id is None:
            raise ValueError('材料版本必须附带材料编号')
        return self


class Contact(Input):
    id: UUID
    kind: Literal['draft', 'sent', 'reply', 'note'] = 'note'
    person: str = Field(default='', max_length=160)
    happened_at: AwareDatetime | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]


class Offer(Input):
    degree: str = Field(default='', max_length=160)
    mentor: str = Field(default='', max_length=160)
    location: str = Field(default='', max_length=160)
    funding: str = Field(default='', max_length=1000)
    conditions: str = Field(default='', max_length=3000)
    notes: str = Field(default='', max_length=3000)
    confirm_by: AwareDatetime | None = None
    decision: Literal['pending', 'accepted', 'declined'] = 'pending'


class ProjectData(Input):
    school: Short
    department: str = Field(default='', max_length=160)
    program: str = Field(default='', max_length=160)
    cycle: str = Field(default='预推免', max_length=80)
    stage: Stage = 'planning'
    profile_revision: int | None = Field(default=None, ge=1)
    deadline: AwareDatetime | None = None
    interview_at: AwareDatetime | None = None
    follow_up_at: AwareDatetime | None = None
    source_url: HttpUrl | None = None
    notes: str = Field(default='', max_length=6000)
    material_requirements: str = Field(default='', max_length=12000)
    checklist: list[ChecklistItem] = Field(default_factory=list, max_length=40)
    contacts: list[Contact] = Field(default_factory=list, max_length=80)
    offer: Offer | None = None
    archived: bool = False

    @field_validator('source_url')
    @classmethod
    def public_link(cls, value):
        if value and (value.username or value.password): raise ValueError('来源链接不能包含登录凭据')
        return value

    @model_validator(mode='after')
    def distinct_items(self):
        for rows in (self.checklist, self.contacts):
            if len({row.id for row in rows}) != len(rows): raise ValueError('列表编号不能重复')
        return self


class Create(Input):
    request_id: UUID
    data: ProjectData


class Edit(Create):
    expected_revision: int = Field(ge=1)


class MaterialReference(Input):
    item_id: UUID
    material_id: UUID
    revision: int
    title: str


class ProjectRead(Input):
    id: UUID
    revision: int
    created_at: str
    updated_at: str
    data: ProjectData
    material_refs: list[MaterialReference]
    profile_hash: str | None
    change: str


class ProjectPage(Input):
    items: list[ProjectRead]
    total: int
    offset: int
    limit: int


class Version(Input):
    revision: int
    updated_at: str
    change: str
    school: str
    stage: Stage


class Reminder(Input):
    id: str
    project_id: UUID
    title: str
    kind: Literal['application', 'interview', 'offer', 'follow_up']
    due_at: AwareDatetime
    level: Literal['overdue', 'today', 'upcoming']
    dismissed: bool
    source_url: str | None


class ReminderPage(Input):
    generated_at: str
    timezone: Literal['Asia/Shanghai'] = 'Asia/Shanghai'
    items: list[Reminder]


class Compare(Input):
    projects: list[ProjectRead]
    note: str = '并列展示本人填写的Offer信息；空白代表未提供，不推断录取、资助或培养条件。'


class MessageImport(Create):
    confirmed: Literal[True]
