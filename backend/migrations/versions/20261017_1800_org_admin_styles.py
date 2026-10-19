"""organizations, roles, org settings, styles

Revision ID: b37d2c9a4e51
Revises: b41c72ad9e05
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "b37d2c9a4e51"
down_revision = "b41c72ad9e05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.add_column(
        "users",
        sa.Column("role", sa.String(length=16), server_default="member", nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("org_id", UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index(op.f("ix_users_org_id"), "users", ["org_id"])

    # 存量用户并入默认组织，最早的一位成为管理员
    op.execute(
        """
        INSERT INTO organizations (id, name)
        VALUES ('00000000-0000-0000-0000-000000000001', '默认组织')
        ON CONFLICT (name) DO NOTHING
        """
    )
    op.execute(
        """
        UPDATE users SET org_id = '00000000-0000-0000-0000-000000000001'
        WHERE org_id IS NULL
        """
    )
    op.execute(
        """
        WITH oldest AS (
            SELECT id FROM users
            WHERE org_id = '00000000-0000-0000-0000-000000000001'
            ORDER BY created_at
            LIMIT 1
        )
        UPDATE users SET role = 'admin'
        WHERE id IN (SELECT id FROM oldest)
        """
    )

    op.create_table(
        "org_settings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("image_api_base_url", sa.String(length=512), server_default="", nullable=False),
        sa.Column("image_api_key", sa.String(length=512), server_default="", nullable=False),
        sa.Column("image_models", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("default_image_model", sa.String(length=128), server_default="", nullable=False),
        sa.Column("planner_model", sa.String(length=128), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id"),
    )

    op.create_table(
        "styles",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("org_id", sa.UUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_styles_org_id"), "styles", ["org_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_styles_org_id"), table_name="styles")
    op.drop_table("styles")
    op.drop_table("org_settings")
    op.drop_index(op.f("ix_users_org_id"), table_name="users")
    op.drop_column("users", "org_id")
    op.drop_column("users", "role")
    op.drop_table("organizations")
