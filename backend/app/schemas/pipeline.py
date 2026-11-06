import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.tool_run import RunStatus
from app.schemas.asset import AssetOut
from app.schemas.run import GenerateIn, RunOut

MAX_PIPELINE_IMAGES = 1000
DEFAULT_REFERENCE_PROMPT = (
    "参考图片中的主体、构图和风格，生成一张新的高质量图片，保持主体特征一致。"
)


class PipelineIn(GenerateIn):
    name: Annotated[str, Field(min_length=1, max_length=80)] = "生图流水线"
    count: Annotated[int, Field(ge=1, le=MAX_PIPELINE_IMAGES)] = 10

    @model_validator(mode="before")
    @classmethod
    def _reference_prompt(cls, value):
        if isinstance(value, dict) and value.get("reference_asset_ids"):
            prompt = value.get("prompt")
            if prompt is None or isinstance(prompt, str) and not prompt.strip():
                return {**value, "prompt": DEFAULT_REFERENCE_PROMPT}
        return value

    @field_validator("name")
    @classmethod
    def _require_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("任务名称不能为空")
        return value


class PipelineSummary(BaseModel):
    run: RunOut
    name: str
    total: int
    succeeded: int
    failed: int
    canceled: int
    running: int
    queued: int
    created_at: datetime


class PipelineItemOut(BaseModel):
    index: int
    run_id: uuid.UUID
    status: RunStatus
    error: str | None
    output: AssetOut | None = None


class PipelineOut(PipelineSummary):
    input: PipelineIn
    references: list[AssetOut]
    items: list[PipelineItemOut]
    offset: int
    limit: int
