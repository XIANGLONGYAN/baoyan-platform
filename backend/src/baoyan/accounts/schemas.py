"""Public schemas deliberately exclude privilege flags and password hashes."""
import uuid
from typing import Annotated, Literal
from fastapi_users.schemas import CreateUpdateDictModel
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]
Bio = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Year = Annotated[int, Field(ge=2000, le=2100, strict=True)]


class UserCreate(CreateUpdateDictModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=10, max_length=128, repr=False, json_schema_extra={"writeOnly": True})
    display_name: Name
    invite_code: str | None = Field(default=None, max_length=512, exclude=True, repr=False, json_schema_extra={"writeOnly": True})

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        return value.casefold()


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: EmailStr
    is_verified: bool
    display_name: str


class ProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    display_name: Name
    university: ShortText
    major: ShortText
    graduation_year: Year | None
    target_direction: ShortText
    bio: Bio


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Name | None = None
    university: ShortText | None = None
    major: ShortText | None = None
    graduation_year: Year | None = None
    target_direction: ShortText | None = None
    bio: Bio | None = None

    @field_validator("display_name", "university", "major", "target_direction", "bio")
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError("字段必须是字符串。")
        return value


class AuthConfig(BaseModel):
    registration_mode: Literal["open", "invite", "closed"]
    email_delivery: Literal["local", "smtp", "disabled"]
