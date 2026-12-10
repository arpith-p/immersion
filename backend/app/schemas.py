from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field("", max_length=200)
    organization_name: str | None = Field(None, max_length=200)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=72)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(_Out):
    id: str
    email: str
    full_name: str
    organization_id: str | None


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=5000)


class ProjectPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)


class ProjectOut(_Out):
    id: str
    name: str
    description: str
    owner_id: str
    organization_id: str | None
    created_at: datetime
    updated_at: datetime


class FileOut(_Out):
    id: str
    project_id: str
    kind: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    parent_file_id: str | None
    ir_version: int | None
    created_at: datetime


class AnalyzeIn(BaseModel):
    file_id: str
    pixels_per_meter: float | None = Field(None, gt=0)
    known_pixel_distance: float | None = Field(None, gt=0)
    known_real_meters: float | None = Field(None, gt=0)
    confirm_overwrite: bool = False


class GenerateIn(BaseModel):
    version: int | None = None


class JobOut(_Out):
    id: str
    project_id: str
    kind: str
    status: str
    stage: str
    error: str | None
    result: dict | None
    created_at: datetime
    finished_at: datetime | None


class IRVersionOut(_Out):
    version: int
    source: str
    note: str
    created_at: datetime


class IRSaveIn(BaseModel):
    ir: dict
    note: str = Field("", max_length=500)
    base_version: int | None = None


class InteriorIn(BaseModel):
    room_ids: list[str] | None = None
