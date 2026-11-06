"""org settings: image provider protocol

Revision ID: c5e8f1a2b3d4
Revises: b37d2c9a4e51
"""

import sqlalchemy as sa
from alembic import op

revision = "c5e8f1a2b3d4"
down_revision = "b37d2c9a4e51"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """图像服务协议：空 = 跟随全局 .env；dashscope / openai。"""
    op.add_column(
        "org_settings",
        sa.Column("image_provider", sa.String(length=32), server_default="", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("org_settings", "image_provider")
