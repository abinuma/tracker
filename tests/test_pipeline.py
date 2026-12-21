import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from tracker.models_core import FetchResult, MatchResult, RawMessage
from tracker.pipeline import Pipeline
from tracker.sources.telegram_reader import SessionInvalidError


class FakeSource:
    def __init__(self, fetch_result: FetchResult, delay: float = 0) -> None:
        self.fetch_result = fetch_result
        self.delay = delay
        self.calls = 0

    async def fetch(self, states, lookback):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.fetch_result


class FakeMatcher:
    def __init__(self, result: MatchResult) -> None:
        self.result = result
        self.texts: list[str] = []

    def match(self, text: str) -> MatchResult:
        self.texts.append(text)
        return self.result


class FakeRepo:
    def __init__(self, jobs=None) -> None:
        self.jobs = list(jobs or [])
        self.states = {}
        self.run_id = 1
        self.started = 0
        self.finished: list[tuple] = []
        self.saved: list[tuple] = []
        self.sent: list[int] = []

    async def get_states(self):
        return self.states

    async def save_matches_and_states(self, matches, new_states, titles):
        self.saved.append((matches, new_states, titles))
        self.states.update(new_states)
        return len(matches)

    async def get_unsent_jobs(self, limit):
        return self.jobs[:limit]

    async def mark_sent(self, job_ids):
        self.sent.extend(job_ids)

    async def try_start_run(self, trigger):
        self.started += 1
        return self.run_id

    async def finish_run(self, run_id, status, stats, error=None):
        self.finished.append((run_id, status, stats, error))


class FakeNotifier:
    def __init__(self, sent_ids=None, error=None) -> None:
        self.sent_ids = sent_ids or []
        self.error = error
        self.jobs_calls: list[list] = []
        self.summaries: list[dict] = []
        self.alerts: list[str] = []

    async def send_jobs(self, chat_id, jobs):
        self.jobs_calls.append(jobs)
        if self.error:
            raise self.error
        return self.sent_ids

    async def send_summary(self, chat_id, stats):
        self.summaries.append(stats)
        return []

    async def send_alert(self, chat_id, text):
        self.alerts.append(text)
        return []


def settings(**overrides):
    values = {
        "first_run_lookback_hours": 24,
        "max_matches_per_run": 2,
        "owner_user_id": 42,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def sample_message(message_id: int = 1) -> RawMessage:
    return RawMessage("tg:1", "Jobs", message_id, "Python role", datetime.now(UTC), "link")


def make_pipeline(fetch_result, match_result, repo=None, notifier=None, **kwargs):
    return Pipeline(
        FakeSource(fetch_result, kwargs.pop("delay", 0)),
        FakeMatcher(match_result),
        repo or FakeRepo(),
        notifier or FakeNotifier(),
        settings(**kwargs),
    )


@pytest.mark.asyncio
async def test_happy_path_persists_matches_sends_and_finishes() -> None:
    repo = FakeRepo([SimpleNamespace(id=9)])
    notifier = FakeNotifier([101])
    pipeline = make_pipeline(
        FetchResult([sample_message()], {"tg:1": 1}, []),
        MatchResult(True, 2.0, ["python"], []),
        repo,
        notifier,
    )
    result = await pipeline.run_check("button")
    assert result.new_matches == 1
    assert result.sent == 1
    assert repo.sent == [101]
    assert repo.finished[0][1] == "ok"
    assert notifier.summaries[0]["messages_scanned"] == 1


@pytest.mark.asyncio
async def test_no_matches_still_advances_state() -> None:
    repo = FakeRepo()
    pipeline = make_pipeline(
        FetchResult([sample_message()], {"tg:1": 8}, []),
        MatchResult(False, 0.0, [], []),
        repo,
    )
    result = await pipeline.run_check("schedule")
    assert result.new_matches == 0
    assert repo.states == {"tg:1": 8}
    assert repo.saved[0][0] == []


@pytest.mark.asyncio
async def test_notifier_failure_finishes_error_and_leaves_jobs_unmarked() -> None:
    repo = FakeRepo([SimpleNamespace(id=9)])
    notifier = FakeNotifier(error=RuntimeError("send failed"))
    pipeline = make_pipeline(
        FetchResult([sample_message()], {"tg:1": 1}, []),
        MatchResult(True, 1.0, ["python"], []),
        repo,
        notifier,
    )
    result = await pipeline.run_check("button")
    assert result.errors == ["send failed"]
    assert repo.sent == []
    assert repo.finished[0][1] == "error"
    assert notifier.alerts == ["The check failed. Please try again."]


@pytest.mark.asyncio
async def test_concurrent_second_call_is_skipped() -> None:
    pipeline = make_pipeline(FetchResult([], {}, []), MatchResult(False, 0, [], []), delay=0.05)
    first, second = await asyncio.gather(
        pipeline.run_check("button"), pipeline.run_check("schedule")
    )
    assert sorted([first.skipped, second.skipped]) == [False, True]
    assert pipeline.source.calls == 1


@pytest.mark.asyncio
async def test_invalid_session_alerts_without_retry() -> None:
    class InvalidSource(FakeSource):
        async def fetch(self, states, lookback):
            raise SessionInvalidError("revoked")

    repo = FakeRepo()
    notifier = FakeNotifier()
    pipeline = Pipeline(
        InvalidSource(FetchResult([], {}, [])),
        FakeMatcher(MatchResult(False, 0, [], [])),
        repo,
        notifier,
        settings(),
    )
    result = await pipeline.run_check("button")
    assert result.errors == ["revoked"]
    assert "generate a new one" in notifier.alerts[0]
    assert repo.started == 1
    assert repo.finished[0][1] == "error"


@pytest.mark.asyncio
async def test_source_errors_are_included_in_summary() -> None:
    repo = FakeRepo()
    notifier = FakeNotifier()
    pipeline = make_pipeline(
        FetchResult([], {}, ["Jobs: unavailable"]),
        MatchResult(False, 0, [], []),
        repo,
        notifier,
    )
    result = await pipeline.run_check("button")
    assert result.errors == ["Jobs: unavailable"]
    assert notifier.summaries[0]["errors"] == ["Jobs: unavailable"]


@pytest.mark.asyncio
async def test_lock_is_released_after_failure() -> None:
    repo = FakeRepo()
    notifier = FakeNotifier(error=RuntimeError("send failed"))
    pipeline = make_pipeline(FetchResult([], {}, []), MatchResult(False, 0, [], []), repo, notifier)
    await pipeline.run_check("button")
    notifier.error = None
    result = await pipeline.run_check("button")
    assert not result.skipped
