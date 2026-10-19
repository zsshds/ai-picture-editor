from typing import Any

from sqlalchemy import String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import UUIDBase


class SystemSetting(UUIDBase):
    """运行时可调的系统配置，键值对存储。

    与 .env 的区别：写入数据库后所有进程（API、Worker）立即读到，无需重启。
    """

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
