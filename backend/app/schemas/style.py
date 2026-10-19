import uuid

from pydantic import BaseModel, Field, field_validator


class StyleIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1, max_length=2000)

    @field_validator("name", "prompt")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("内容不能为空")
        return value


class StyleOut(StyleIn):
    id: uuid.UUID

    model_config = {"from_attributes": True}
