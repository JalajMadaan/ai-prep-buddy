"""eval runs

Revision ID: 7c2e4a9d1f08
Revises: 49b1f935f442
Create Date: 2026-12-10 01:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "7c2e4a9d1f08"
down_revision: str | None = "49b1f935f442"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "eval_runs",
        sa.Column("suite", sa.String(length=64), nullable=False),
        sa.Column("git_sha", sa.String(length=64), nullable=False),
        sa.Column("git_ref", sa.String(length=128), nullable=True),
        sa.Column("dataset_version", sa.String(length=64), nullable=True),
        sa.Column("report_blob_key", sa.String(length=256), nullable=True),
        sa.Column(
            "prompt_versions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "models",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "metrics",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_eval_runs_suite"), "eval_runs", ["suite"], unique=False)
    op.create_index(op.f("ix_eval_runs_git_ref"), "eval_runs", ["git_ref"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_eval_runs_git_ref"), table_name="eval_runs")
    op.drop_index(op.f("ix_eval_runs_suite"), table_name="eval_runs")
    op.drop_table("eval_runs")
