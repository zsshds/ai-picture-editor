import uuid

from pydantic import BaseModel, Field, field_validator

from app.config import get_settings


class StyleIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1)

    @field_validator("prompt")
    @classmethod
    def _limit_prompt(cls, value: str) -> str:
        limit = get_settings().style_prompt_max_length
        if len(value) > limit:
            raise ValueError(f"风格提示词不能超过 {limit} 个字符")
        return value

    @field_validator("name", "prompt")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("内容不能为空")
        return value


class StyleOut(BaseModel):
    # 读取已有预设不受当前写入限额约束。
    id: uuid.UUID
    name: str
    prompt: str

    model_config = {"from_attributes": True}
