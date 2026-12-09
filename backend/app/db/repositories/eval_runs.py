"""Eval-run repository: persist a run and fetch the last run for a suite."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.eval_run import EvalRun


class EvalRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def insert(
        self,
        *,
        suite: str,
        git_sha: str = "",
        git_ref: str | None = None,
        dataset_version: str | None = None,
        report_blob_key: str | None = None,
        prompt_versions: dict[str, Any] | None = None,
        models: dict[str, Any] | None = None,
        metrics: dict[str, Any] | None = None,
    ) -> EvalRun:
        run = EvalRun(
            suite=suite,
            git_sha=git_sha,
            git_ref=git_ref,
            dataset_version=dataset_version,
            report_blob_key=report_blob_key,
            prompt_versions=prompt_versions or {},
            models=models or {},
            metrics=metrics or {},
        )
        self._session.add(run)
        return run

    async def latest(self, suite: str, *, git_ref: str | None = None) -> EvalRun | None:
        """Most recent run for a suite, optionally filtered to a branch (e.g. main).

        UUIDv7 primary keys are time-ordered, so ``order_by(id desc)`` is newest
        first without needing a separate timestamp index.
        """
        stmt = select(EvalRun).where(EvalRun.suite == suite)
        if git_ref is not None:
            stmt = stmt.where(EvalRun.git_ref == git_ref)
        stmt = stmt.order_by(EvalRun.id.desc()).limit(1)
        result = await self._session.execute(stmt)
        return result.scalars().one_or_none()
