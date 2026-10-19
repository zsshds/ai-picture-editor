import uuid

from pydantic import BaseModel, Field, field_validator


class OrgOut(BaseModel):
    id: uuid.UUID
    name: str


class MemberOut(BaseModel):
    id: uuid.UUID
    username: str
    role: str
    org_id: uuid.UUID | None = None

    model_config = {"from_attributes": True}


class OrgDetailOut(OrgOut):
    members: list[MemberOut] = []


class OrgCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("组织名不能为空")
        return value


class MemberAddIn(BaseModel):
    username: str = Field(min_length=3, max_length=32)


class MemberRoleIn(BaseModel):
    role: str = Field(pattern="^(admin|member)$")
