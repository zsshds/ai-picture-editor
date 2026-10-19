from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import UUIDBase


class Organization(UUIDBase):
    """组织：成员、模型设置与风格都以组织为边界共享。"""

    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(64), unique=True)
