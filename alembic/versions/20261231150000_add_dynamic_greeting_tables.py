"""Add user_greeting_preferences, org_greeting_notes, and office_occasions tables.

Revision ID: 20261231150000
Revises: 20261228163000
Create Date: 2026-12-31 15:00:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261231150000"
down_revision = "20261228163000"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_greeting_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("display_name_override", sa.String(length=100), nullable=True),
        sa.Column(
            "language",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'en-IN'"),
        ),
        sa.Column(
            "tone",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'calm'"),
        ),
        sa.Column(
            "show_work_context",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_occasions",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "allow_subtle_emoji",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "speak_on_voice_open",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("user_id", name="uq_user_greeting_preferences_user_id"),
    )
    op.create_index(
        "ix_user_greeting_preferences_company_id",
        "user_greeting_preferences",
        ["company_id"],
    )
    op.create_index(
        "ix_user_greeting_preferences_user_id",
        "user_greeting_preferences",
        ["user_id"],
    )
    op.create_index(
        "ix_user_greeting_preferences_company_user",
        "user_greeting_preferences",
        ["company_id", "user_id"],
    )

    op.create_table(
        "org_greeting_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("message", sa.String(length=280), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "updated_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("company_id", name="uq_org_greeting_notes_company_id"),
    )
    op.create_index(
        "ix_org_greeting_notes_company_id",
        "org_greeting_notes",
        ["company_id"],
    )
    op.create_index(
        "ix_org_greeting_notes_active_expiry",
        "org_greeting_notes",
        ["company_id", "is_active", "expires_at"],
    )

    op.create_table(
        "office_occasions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("month_day", sa.String(length=5), nullable=False),
        sa.Column("greeting_line", sa.String(length=240), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "company_id",
            "title",
            "month_day",
            name="uq_office_occasions_company_title_month_day",
        ),
    )
    op.create_index(
        "ix_office_occasions_company_id",
        "office_occasions",
        ["company_id"],
    )
    op.create_index(
        "ix_office_occasions_company_month_day",
        "office_occasions",
        ["company_id", "month_day"],
    )


def downgrade() -> None:
    op.drop_index("ix_office_occasions_company_month_day", table_name="office_occasions")
    op.drop_index("ix_office_occasions_company_id", table_name="office_occasions")
    op.drop_table("office_occasions")

    op.drop_index("ix_org_greeting_notes_active_expiry", table_name="org_greeting_notes")
    op.drop_index("ix_org_greeting_notes_company_id", table_name="org_greeting_notes")
    op.drop_table("org_greeting_notes")

    op.drop_index("ix_user_greeting_preferences_company_user", table_name="user_greeting_preferences")
    op.drop_index("ix_user_greeting_preferences_user_id", table_name="user_greeting_preferences")
    op.drop_index("ix_user_greeting_preferences_company_id", table_name="user_greeting_preferences")
    op.drop_table("user_greeting_preferences")
