"""job_post industry

Revision ID: d5f8c3a1e6b2
Revises: c4e7a2b9d3f1
Create Date: 2026-12-11 00:03:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5f8c3a1e6b2"
down_revision: str | None = "c4e7a2b9d3f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_posts", sa.Column("industry", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("job_posts", "industry")
