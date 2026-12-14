"""Canonical profile fields and confirmation rules; never infer missing answers."""
from __future__ import annotations

from datetime import date
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Text = Annotated[str, StringConstraints(max_length=6000)]
Short = Annotated[str, StringConstraints(max_length=300)]
Choices = Annotated[list[Short], Field(max_length=40)]


class Section(BaseModel):
    # Preserve the richer confirmed fields of the existing questionnaire on import.
    # Only the enclosing request defines ownership, consent and versions.
    model_config = ConfigDict(extra="allow")


class Application(Section):
    progress: Choices = Field(default_factory=list)
    notes: Text = ""


class Path(Section):
    accepted_paths: Choices = Field(default_factory=list)
    primary: Short = ""


class Goal(Section):
    goals: Choices = Field(default_factory=list)
    primary: Short = ""


class Background(Section):
    school: Short = ""
    major: Short = ""
    entry_year: int | None = Field(default=None, ge=2000, le=2100, strict=True)
    qualification: Short = ""
    rank: int | None = Field(default=None, ge=1, strict=True)
    cohort: int | None = Field(default=None, ge=1, strict=True)
    rank_basis: Short = ""
    grade_value: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    grade_scale: Short = ""

    @model_validator(mode="after")
    def consistent_scores(self):
        if (self.rank is None) != (self.cohort is None):
            raise ValueError("排名与总人数须同时填写，或均留空。")
        if self.rank is not None and self.rank > self.cohort:
            raise ValueError("排名不能大于总人数。")
        if (self.grade_value is not None) != bool(self.grade_scale.strip()):
            raise ValueError("成绩与计分制须同时填写，或均留空。")
        if self.grade_value is not None:
            import re
            maximum = re.match(r"^\s*(\d+(?:\.\d+)?)\s*分制", self.grade_scale)
            if maximum and self.grade_value > float(maximum[1]):
                raise ValueError("成绩不能超过计分制满分。")
        return self


class English(Section):
    languages: Choices = Field(default_factory=list)
    notes: Text = ""


class Experience(Section):
    status: Short = ""
    manual_story: Text = ""
    projects: list[dict] = Field(default_factory=list, max_length=30)
    independent_outcomes: list[dict] = Field(default_factory=list, max_length=30)


class Notes(Section):
    notes: Text = ""


class Interests(Section):
    clarity: Short = ""
    custom_topic: Text = ""
    accepted_topics: Choices = Field(default_factory=list)
    future_goal: dict = Field(default_factory=dict)


class Methods(Section):
    accepted_methods: Choices = Field(default_factory=list)
    primary: Short = ""


class Transition(Section):
    cross_scope: Short = ""
    target_name: Short = ""
    target_discipline: dict = Field(default_factory=dict)


class Career(Section):
    routes: Choices = Field(default_factory=list)
    notes: Text = ""


class Priorities(Section):
    selected: Choices = Field(default_factory=list)
    primary: Short = ""


class Location(Section):
    mode: Short = ""
    preferred_regions: Choices = Field(default_factory=list)
    notes: Text = ""


class Strategy(Section):
    strategy: Short = ""


class Constraints(Section):
    mode: Short = ""
    description: Text = ""
    hard_constraints: dict = Field(default_factory=dict)


class StudentProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application: Application = Field(default_factory=Application)
    path: Path = Field(default_factory=Path)
    goal: Goal = Field(default_factory=Goal)
    background: Background = Field(default_factory=Background)
    english: English = Field(default_factory=English)
    experience: Experience = Field(default_factory=Experience)
    skills: Notes = Field(default_factory=Notes)
    interests: Interests = Field(default_factory=Interests)
    methods: Methods = Field(default_factory=Methods)
    transition: Transition = Field(default_factory=Transition)
    career: Career = Field(default_factory=Career)
    priorities: Priorities = Field(default_factory=Priorities)
    guidance: Notes = Field(default_factory=Notes)
    location: Location = Field(default_factory=Location)
    strategy: Strategy = Field(default_factory=Strategy)
    constraints: Constraints = Field(default_factory=Constraints)
    materials: Notes = Field(default_factory=Notes)
    supplement: Notes = Field(default_factory=Notes)


class Issue(BaseModel):
    field: str
    message: str


def profile_issues(p: StudentProfile) -> list[Issue]:
    issues = []

    def require(ok, field, message):
        if not ok:
            issues.append(Issue(field=field, message=message))

    require(any(s.strip() for s in p.application.progress), "application", "请选择申请进展。")
    require(any(s.strip() for s in p.path.accepted_paths), "path", "请选择升学路径，也可保留未知。")
    require(any(s.strip() for s in p.goal.goals), "goal", "请选择希望获得的帮助。")
    b = p.background
    require(b.school.strip() and b.major.strip() and b.entry_year and b.qualification.strip(),
            "background", "请填写院校、专业、申请入学年份与推免资格状态。")
    require(any(s.strip() for s in p.english.languages), "english", "请确认外语信息，也可选择暂无。")
    e = p.experience
    require(e.status.strip(), "experience", "请确认代表经历的填写状态。")
    if e.status == "有相关经历或成果":
        require(len(e.manual_story.strip()) >= 10 or e.projects or e.independent_outcomes,
                "experience", "请用至少10个字说明个人贡献，或补充结构化经历。")
    i = p.interests
    require(i.clarity.strip(), "interests", "请选择研究方向的明确程度。")
    if i.clarity and i.clarity != "还没有想法":
        require(i.custom_topic.strip() or any(t.strip() for t in i.accepted_topics)
                or i.future_goal.get("priority_domains"), "interests", "请写下或确认希望研究的方向。")
    require(any(s.strip() for s in p.methods.accepted_methods), "methods", "请选择研究方法，也可保留未知。")
    require(p.transition.cross_scope.strip(), "transition", "请选择跨专业意向。")
    if p.transition.cross_scope == "想跨到其他学科":
        # Same rule as mentor matching's profile-contract.mjs: a catalog discipline, not just a typed name.
        require(p.transition.target_discipline.get("id"), "transition", "请确认想转向的学科。")
    require(any(s.strip() for s in p.career.routes), "career", "请选择长期发展意向，也可保留未知。")
    require(any(s.strip() for s in p.priorities.selected), "priorities", "请选择关注因素，也可保留未知。")
    require(p.location.mode.strip(), "location", "请确认地区偏好。")
    require(p.strategy.strategy.strip(), "strategy", "请选择申请策略。")
    require(p.constraints.mode.strip(), "constraints", "请确认硬性条件。")
    # Same rules as mentor matching's profile-contract.mjs: a required condition is an entry in
    # hard_constraints, and every entry says what it allows or describes itself.
    if p.constraints.mode == "有必须满足的条件":
        require(p.constraints.hard_constraints, "constraints", "请明确必须满足的条件。")
    texts = lambda v: isinstance(v, list) and bool(v) and all(isinstance(x, str) and x.strip() for x in v)
    for name, item in p.constraints.hard_constraints.items():
        if not isinstance(item, dict) or not (texts(item.get("allowed")) or texts(item.get("preferred_regions"))
                                              or str(item.get("description") or "").strip()):
            issues.append(Issue(field="constraints", message=f"请写清“{name}”的具体条件。"))
    return issues


class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(default="", max_length=40)
    phone: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=120)

    @field_validator("name", "phone", "email", mode="before")
    @classmethod
    def trimmed(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("phone")
    @classmethod
    def phone_shape(cls, value):
        if value and not re.fullmatch(r"[0-9+\- ]+", value):
            raise ValueError("手机只能包含数字、+、- 和空格。")
        return value

    @field_validator("email")
    @classmethod
    def email_shape(cls, value):
        if value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("邮箱格式不正确。")
        return value


Category = Literal['education', 'language', 'research', 'project', 'publication', 'competition', 'honor', 'skill', 'internship', 'student_work']
CATEGORIES = {'education': '教育与成绩', 'language': '语言考试', 'research': '科研经历', 'project': '项目与实践',
              'publication': '论文与成果', 'competition': '竞赛获奖', 'honor': '奖学金与荣誉', 'skill': '技能与证书',
              'internship': '实习', 'student_work': '学生工作'}



class Basic(Contact):
    # Old questionnaire contact fields were unvalidated. Keep them readable during migration;
    # new basic writes still validate against Contact below.
    name: str = ''
    phone: str = ''
    email: str = ''

    @field_validator('phone')
    @classmethod
    def phone_shape(cls, value):
        return value

    @field_validator('email')
    @classmethod
    def email_shape(cls, value):
        return value

    undergraduate_start: str = ''
    undergraduate_end: str = ''
    entry_year: int | None = Field(None, ge=2000, le=2100, strict=True)
    qualification: str = Field('', max_length=300)
    application_progress: list[str] = Field(default_factory=list, max_length=40)
    gender: str = Field('', max_length=40)
    birth_date: str = ''
    ethnicity: str = Field('', max_length=80)
    political_status: str = Field('', max_length=80)
    id_number: str = Field('', max_length=40)
    # School-specific short fields are kept locally for the next application form, never model facts.
    form_fields: dict[Annotated[str, StringConstraints(min_length=1, max_length=500)],
                      Annotated[str, StringConstraints(max_length=6000)]] = Field(default_factory=dict, max_length=100)

    @field_validator('undergraduate_start', 'undergraduate_end')
    @classmethod
    def month(cls, value):
        if value and not re.fullmatch(r'(19|20)\d{2}-(0[1-9]|1[0-2])', value):
            raise ValueError('年月格式须为 YYYY-MM。')
        return value

    @field_validator('birth_date')
    @classmethod
    def birthday(cls, value):
        if value and date.fromisoformat(value).isoformat() != value:
            raise ValueError('出生日期格式须为 YYYY-MM-DD。')
        return value

    @model_validator(mode='after')
    def chronological(self):
        if self.undergraduate_start and self.undergraduate_end and self.undergraduate_start > self.undergraduate_end:
            raise ValueError('本科毕业时间不能早于入学时间。')
        return self


class ResumeRecord(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: UUID
    category: Category
    name: str = Field(min_length=1, max_length=300)
    role: str = Field('', max_length=300)
    organization: str = Field('', max_length=300)
    start_month: str = ''
    end_month: str = ''
    description: list[str] = Field(default_factory=list, max_length=40)
    level: str = Field('', max_length=300)
    featured: bool = False
    featured_order: int = Field(0, ge=0, le=10000)
    file_ids: list[UUID] = Field(default_factory=list, max_length=100)
    # Exact legacy values preserve richer questionnaire facts without inventing them.
    source_section: Literal['background', 'english', 'experience', 'skills'] | None = None
    source_key: str = Field('', max_length=300)
    details: dict = Field(default_factory=dict)

    _month = field_validator('start_month', 'end_month')(Basic.month.__func__)

    @model_validator(mode='after')
    def validate_record(self):
        if self.start_month and self.end_month and self.start_month > self.end_month:
            raise ValueError('结束时间不能早于开始时间。')
        if any(not isinstance(x, str) or len(x) > 6000 for x in self.description):
            raise ValueError('描述过长。')
        self.file_ids = list(dict.fromkeys(self.file_ids))
        if self.category == 'education':
            Background.model_validate({k: v for k, v in self.details.items() if k not in ('entry_year', 'qualification')})
        return self


class VersionWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0, strict=True)
    request_id: UUID


class BasicWrite(VersionWrite):
    basic: Basic

    @model_validator(mode='after')
    def validate_contact(self):
        Contact.model_validate({k: getattr(self.basic, k) for k in ('name', 'phone', 'email')})
        return self


class RecordWrite(VersionWrite):
    record: ResumeRecord


class ProfileCorrection(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    field: Literal['experience', 'topic', 'regions', 'guidance', 'career', 'supplement']
    value: str = Field(min_length=1, max_length=1200)
    record_id: UUID | None = None

    @model_validator(mode='after')
    def valid_target(self):
        if self.record_id and self.field != 'experience':
            raise ValueError('只有经历可以指定履历。')
        if self.field == 'regions':
            regions = [s.strip() for s in re.split(r'[、,，\n]', self.value) if s.strip()]
            if not regions or len(regions) > 40 or any(len(s) > 300 for s in regions):
                raise ValueError('请核对地区名称。')
        return self


class ProfileWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_profile: StudentProfile
    expected_revision: int = Field(ge=0, strict=True)
    request_id: UUID
    confirmed: Literal[True]
    data_processing_consent: Literal[True]
    original_profile: dict | None = None
    questionnaire_state: dict | None = None
    # The profile page saves one section at a time; missing answers are recorded as gaps.
    allow_incomplete: bool = Field(default=False, strict=True)
    # Contact edited on the profile page; replaces original_profile.contact while the rest is carried forward.
    contact: Contact | None = None
    review_changes: list[ProfileCorrection] = Field(default_factory=list, max_length=12)


class DraftWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_profile: StudentProfile
    expected_revision: int = Field(ge=0, strict=True)


class DraftRead(BaseModel):
    student_profile: StudentProfile
    revision: int
    updated_at: str


class Evidence(BaseModel):
    path: str
    source: Literal["user_confirmed_self_report"] = "user_confirmed_self_report"
    independently_verified: Literal[False] = False


class ProfileRead(BaseModel):
    schema_version: Literal["baoyan_student_profile.v1.0"] = "baoyan_student_profile.v1.0"
    contract_version: Literal["profile-intake.v1"] = "profile-intake.v1"
    agent: Literal["data-acquisition"] = "data-acquisition"
    agent_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["complete"] = "complete"
    submission_id: UUID
    profile_revision: int
    profile_hash: str
    created_at: str
    student_profile: StudentProfile
    evidence: list[Evidence]
    gaps: list[str]
    model_requests: Literal[0] = 0
    search_requests: Literal[0] = 0
    basic: Basic | None = None
    resume_records: list[ResumeRecord] | None = None
    original_profile: dict | None = None
    questionnaire_state: dict | None = None


class RevisionSummary(BaseModel):
    submission_id: UUID
    profile_revision: int
    profile_hash: str
    created_at: str


class ProfileStatus(BaseModel):
    latest: ProfileRead | None
    draft: DraftRead | None
    revisions: list[RevisionSummary]
    # A visit, a questionnaire draft or any confirmed profile counts as started.
    questionnaire_started: bool = False


class ValidationRead(BaseModel):
    complete: bool
    issues: list[Issue]
