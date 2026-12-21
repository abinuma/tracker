import os
from datetime import UTC, datetime, timedelta

import pytest
from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from tracker.config import build_engine_args
from tracker.models_core import NewJob
from tracker.storage.models import Base, Run
from tracker.storage.repository import Repository

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or dotenv_values(".env").get(
    "TEST_DATABASE_URL"
)
pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to the local tracker_test PostgreSQL database",
)


@pytest.fixture
async def engine() -> AsyncEngine:
    assert TEST_DATABASE_URL is not None
    url, args = build_engine_args(TEST_DATABASE_URL)
    database_engine = create_async_engine(url, **args)
    async with database_engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield database_engine
    async with database_engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await database_engine.dispose()


@pytest.fixture
async def repository(
    engine: AsyncEngine,
) -> Repository:
    async with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            await connection.execute(
                text(f'TRUNCATE TABLE "{table.name}" RESTART IDENTITY CASCADE')
            )
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return Repository(session_factory)


def make_job(message_id: int = 1, source_key: str = "tg:1") -> NewJob:
    return NewJob(
        source_key=source_key,
        message_id=message_id,
        text="Python backend role",
        link="https://example.test/job",
        score=1.0,
        matched_terms=["python"],
        posted_at=datetime.now(UTC),
    )


@pytest.mark.asyncio
async def test_deduplicates_repeated_insert(repository: Repository) -> None:
    job = make_job()
    assert await repository.save_matches_and_states([job], {}, {}) == 1
    assert await repository.save_matches_and_states([job], {}, {}) == 0
    assert len(await repository.get_unsent_jobs(10)) == 1


@pytest.mark.asyncio
async def test_state_only_moves_forward(repository: Repository) -> None:
    await repository.save_matches_and_states([], {"tg:1": 10}, {"tg:1": "Jobs"})
    await repository.save_matches_and_states([], {"tg:1": 5}, {"tg:1": "Older title"})
    assert await repository.get_states() == {"tg:1": 10}


@pytest.mark.asyncio
async def test_transaction_rollback_leaves_both_tables_unchanged(repository: Repository) -> None:
    job = make_job()
    with pytest.raises(IntegrityError):
        await repository.save_matches_and_states(
            [job],
            {None: 5},
            {None: "invalid"},  # type: ignore[dict-item]
        )
    assert await repository.get_unsent_jobs(10) == []
    assert await repository.get_states() == {}


@pytest.mark.asyncio
async def test_run_lock_and_stale_detection(repository: Repository) -> None:
    first_id = await repository.try_start_run("manual")
    assert first_id is not None
    assert await repository.try_start_run("manual") is None

    async with repository.session_factory() as session:
        async with session.begin():
            run = await session.get(Run, first_id)
            assert run is not None
            run.started_at = datetime.now(UTC) - timedelta(minutes=11)

    second_id = await repository.try_start_run("manual")
    assert second_id is not None
    assert second_id != first_id


@pytest.mark.asyncio
async def test_mark_sent(repository: Repository) -> None:
    await repository.save_matches_and_states([make_job()], {}, {})
    jobs = await repository.get_unsent_jobs(10)
    await repository.mark_sent([jobs[0].id])
    assert await repository.get_unsent_jobs(10) == []


@pytest.mark.asyncio
async def test_text_is_truncated_and_status_can_change(repository: Repository) -> None:
    job = make_job()
    long_job = NewJob(**{**job.__dict__, "text": "x" * 5000})
    await repository.save_matches_and_states([long_job], {}, {})
    saved = (await repository.get_unsent_jobs(1))[0]
    assert len(saved.text) == 4000
    await repository.set_job_status(saved.id, "saved")
    assert (await repository.get_unsent_jobs(1))[0].status == "saved"
