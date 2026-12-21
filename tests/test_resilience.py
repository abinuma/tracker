import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import InterfaceError

from tracker.pipeline import Pipeline
from tracker.storage.repository import _with_db_retry


@pytest.mark.asyncio
async def test_database_retry_succeeds_after_transient_failure(monkeypatch):
    attempts = 0

    async def operation():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise InterfaceError("connection dropped", None, None)
        return "ok"

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    assert await _with_db_retry(operation) == "ok"
    assert attempts == 2


class FailingRepo:
    async def try_start_run(self, _trigger):
        raise InterfaceError("Neon cold start", None, None)


class AlertNotifier:
    def __init__(self):
        self.alerts = []

    async def send_alert(self, _chat_id, text):
        self.alerts.append(text)
        return []


@pytest.mark.asyncio
async def test_run_start_failure_alerts_owner():
    notifier = AlertNotifier()
    pipeline = Pipeline(
        SimpleNamespace(),
        SimpleNamespace(),
        FailingRepo(),
        notifier,
        SimpleNamespace(owner_user_id=42),
    )
    result = await pipeline.run_check("button")
    assert result.errors == ["Neon cold start"]
    assert notifier.alerts == ["Check failed: Neon cold start"]


@pytest.mark.asyncio
async def test_timeout_alerts_owner(monkeypatch):
    class SlowRepo:
        async def try_start_run(self, _trigger):
            await asyncio.sleep(10)

    notifier = AlertNotifier()
    pipeline = Pipeline(
        SimpleNamespace(),
        SimpleNamespace(),
        SlowRepo(),
        notifier,
        SimpleNamespace(owner_user_id=42),
    )
    monkeypatch.setattr("tracker.pipeline.asyncio.wait_for", _timeout_wait_for)
    result = await pipeline.run_check("button")
    assert result.errors == ["Check failed: timed out after 5 minutes."]
    assert notifier.alerts == ["Check failed: timed out after 5 minutes."]


def _timeout_wait_for(awaitable, _timeout):
    awaitable.close()
    raise TimeoutError
