"""PostgreSQL repository operations."""

import asyncio
from collections.abc import Mapping
from datetime import UTC, timedelta
from functools import wraps
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tracker.models_core import NewJob

from .models import Job, Run, SourceState, utc_now

RunStats = Mapping[str, int]
JobStatus = Literal["new", "saved", "applied", "ignored"]


async def _with_db_retry(operation, attempts: int = 3):
    """Retry transient asyncpg/SQLAlchemy connection failures with short backoff."""

    for attempt in range(attempts):
        try:
            return await operation()
        except (InterfaceError, OperationalError):
            if attempt == attempts - 1:
                raise
            await asyncio.sleep(0.5 * (attempt + 1))


def retry_db_call(method):
    """Retry a repository method after transient database connection failures."""

    @wraps(method)
    async def wrapped(*args, **kwargs):
        return await _with_db_retry(lambda: method(*args, **kwargs))

    return wrapped


class Repository:
    """Persist tracker state through an async SQLAlchemy session factory."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    @retry_db_call
    async def get_states(self) -> dict[str, int]:
        """Return the latest processed message ID for every source."""

        async def operation() -> dict[str, int]:
            async with self.session_factory() as session:
                rows = await session.execute(
                    select(SourceState.source_key, SourceState.last_message_id)
                )
                return {source_key: last_message_id for source_key, last_message_id in rows}

        return await _with_db_retry(operation)

    @retry_db_call
    async def save_matches_and_states(
        self, matches: list[NewJob], new_states: dict[str, int], titles: dict[str, str]
    ) -> int:
        """Insert deduplicated jobs and advance source state in one transaction."""

        async with self.session_factory() as session:
            async with session.begin():
                inserted_ids: list[int] = []
                for match in matches:
                    statement = (
                        insert(Job)
                        .values(
                            source_key=match.source_key,
                            message_id=match.message_id,
                            text=match.text[:4000],
                            link=match.link,
                            score=match.score,
                            matched_terms=match.matched_terms,
                            posted_at=match.posted_at,
                        )
                        .on_conflict_do_nothing(index_elements=["source_key", "message_id"])
                        .returning(Job.id)
                    )
                    result = await session.execute(statement)
                    inserted_id = result.scalar_one_or_none()
                    if inserted_id is not None:
                        inserted_ids.append(inserted_id)

                for source_key, last_message_id in new_states.items():
                    statement = insert(SourceState).values(
                        source_key=source_key,
                        title=titles.get(source_key, source_key),
                        last_message_id=last_message_id,
                        updated_at=utc_now(),
                    )
                    statement = statement.on_conflict_do_update(
                        index_elements=["source_key"],
                        set_={
                            "title": statement.excluded.title,
                            "last_message_id": func.greatest(
                                SourceState.last_message_id, statement.excluded.last_message_id
                            ),
                            "updated_at": statement.excluded.updated_at,
                        },
                    )
                    await session.execute(statement)
                return len(inserted_ids)

    @retry_db_call
    async def get_unsent_jobs(self, limit: int) -> list[Job]:
        """Return unsent jobs ordered by their original posting time."""

        async with self.session_factory() as session:
            result = await session.execute(
                select(Job, SourceState.title)
                .outerjoin(SourceState, SourceState.source_key == Job.source_key)
                .where(Job.sent_at.is_(None))
                .order_by(Job.posted_at)
                .limit(limit)
            )
            jobs: list[Job] = []
            for job, title in result:
                job.source_title = title or job.source_key
                jobs.append(job)
            return jobs

    @retry_db_call
    async def mark_sent(self, job_ids: list[int]) -> None:
        """Mark the specified jobs as sent now."""

        if not job_ids:
            return
        async with self.session_factory() as session:
            async with session.begin():
                await session.execute(
                    update(Job).where(Job.id.in_(job_ids)).values(sent_at=utc_now())
                )

    @retry_db_call
    async def set_job_status(self, job_id: int, status: JobStatus) -> None:
        """Set a job's user-facing status."""

        async with self.session_factory() as session:
            async with session.begin():
                await session.execute(update(Job).where(Job.id == job_id).values(status=status))

    @retry_db_call
    async def try_start_run(
        self, trigger: str, stale_after: timedelta = timedelta(minutes=10)
    ) -> int | None:
        """Start a run unless a non-stale run already exists."""

        now = utc_now()
        stale_before = now - stale_after
        async with self.session_factory() as session:
            async with session.begin():
                result = await session.execute(
                    select(Run).where(Run.status == "running").with_for_update()
                )
                running = list(result.scalars())
                for run in running:
                    started_at = run.started_at
                    if started_at.tzinfo is None:
                        started_at = started_at.replace(tzinfo=UTC)
                    if started_at < stale_before:
                        run.status = "error"
                        run.error = "stale"
                        run.finished_at = now
                    else:
                        return None

                run = Run(trigger=trigger, status="running", started_at=now)
                session.add(run)
                await session.flush()
                return run.id

    @retry_db_call
    async def finish_run(
        self, run_id: int, status: str, stats: RunStats, error: str | None = None
    ) -> None:
        """Finish a run with aggregate statistics and an optional error."""

        async with self.session_factory() as session:
            async with session.begin():
                run = await session.get(Run, run_id)
                if run is None:
                    raise ValueError(f"Run not found: {run_id}")
                run.status = status
                run.finished_at = utc_now()
                run.sources_checked = stats.get("sources_checked", run.sources_checked)
                run.messages_scanned = stats.get("messages_scanned", run.messages_scanned)
                run.new_matches = stats.get("new_matches", run.new_matches)
                run.error = error

    @retry_db_call
    async def recent_runs(self, limit: int = 5) -> list[Run]:
        """Return the most recent runs first."""

        async with self.session_factory() as session:
            result = await session.execute(select(Run).order_by(Run.started_at.desc()).limit(limit))
            return list(result.scalars())

    @retry_db_call
    async def count_jobs_by_status(self) -> dict[str, int]:
        """Return counts grouped by job status."""

        async with self.session_factory() as session:
            result = await session.execute(
                select(Job.status, func.count(Job.id)).group_by(Job.status)
            )
            return {status: count for status, count in result}
