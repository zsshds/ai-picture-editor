import uuid

from pydantic import BaseModel, Field, field_validator

MAX_MODELS = 32


class OrgSettingsIn(BaseModel):
    image_provider: str = Field(default="", max_length=32)
    image_api_base_url: str = Field(default="", max_length=512)
    # 明文存储、明文回显，仅管理员可见（需求如此，不做哈希）
    image_api_key: str = Field(default="", max_length=512)
    image_models: list[str] = Field(default=[], max_length=MAX_MODELS)
    default_image_model: str = Field(default="", max_length=128)
    planner_model: str = Field(default="", max_length=128)

    @field_validator("image_provider", "image_api_base_url", "image_api_key", "default_image_model", "planner_model")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("image_models")
    @classmethod
    def _clean_models(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            name = item.strip()
            if name and name not in cleaned:
                cleaned.append(name)
        return cleaned


class OrgSettingsOut(OrgSettingsIn):
    org_id: uuid.UUID


class OrgModelsOut(BaseModel):
    """成员在创作页需要的模型信息，不含密钥。"""

    models: list[str] = []
    default_model: str = ""
    planner_model: str = ""


class RemoteModelsIn(BaseModel):
    """拉取远端模型列表时的临时覆盖值；缺省用组织已保存的配置。"""

    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=512)

    @field_validator("base_url", "api_key")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class RemoteModelsOut(BaseModel):
    models: list[str] = []
