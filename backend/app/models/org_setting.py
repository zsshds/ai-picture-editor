import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import UUIDBase


class OrgSetting(UUIDBase):
    """组织的模型设置，仅组织管理员可读写。

    API Key 按需求明文存储、明文回显给管理员，不做哈希。
    """

    __tablename__ = "org_settings"

    org_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), unique=True
    )
    # 图像服务协议：空 = 跟随全局 .env；可选 mock / dashscope / openai
    image_provider: Mapped[str] = mapped_column(String(32), default="")
    # 图像服务接入点；空值时回退到全局配置（.env）
    image_api_base_url: Mapped[str] = mapped_column(String(512), default="")
    image_api_key: Mapped[str] = mapped_column(String(512), default="")
    # 创作页可选的生图模型列表，["qwen-image-3.0-pro", ...]
    image_models: Mapped[list] = mapped_column(JSONB, default=list)
    # 成员不选模型时的默认生图模型
    default_image_model: Mapped[str] = mapped_column(String(128), default="")
    # 组织统一的编排（规划）模型；空值时回退到全局配置
    planner_model: Mapped[str] = mapped_column(String(128), default="")
