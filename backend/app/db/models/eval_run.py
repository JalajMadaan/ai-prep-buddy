"""Eval-run model (docs/03 §1): one row per eval suite execution.

Records *what produced which numbers* — the git commit, the prompt versions,
the models and the dataset version — next to the metrics, so a later run can be
compared against the last run on ``main`` and regressions attributed to a change.
The canonical record is the JSONL log under ``evals/reports/`` (CI needs no DB);
this table is the product copy the quality dashboard (M4-T9) queries.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import String
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import UUIDAuditBase


class EvalRun(UUIDAuditBase):
    __tablename__ = "eval_runs"

    suite: Mapped[str] = mapped_column(String(64), index=True)
    git_sha: Mapped[str] = mapped_column(String(64), default="")
    # Branch/ref the run was made on; used to find "the last run on main".
    git_ref: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    dataset_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    report_blob_key: Mapped[str | None] = mapped_column(String(256), nullable=True)
    prompt_versions: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    models: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    metrics: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
