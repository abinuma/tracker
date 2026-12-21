import asyncio

import httpx
import pytest

from tracker.bot.handlers import handle_update
from tracker.main import app
from tracker.pipeline import RunStats


class FakeBot:
    def __init__(self, order: list[str] | None = None) -> None:
        self.calls: list[tuple] = []
        self.order = order if order is not None else []

    async def send_message(self, *args, **kwargs):
        self.order.append("send_message")
        self.calls.append(("send_message", args, kwargs))
        return [1]

    async def answer_callback_query(self, *args, **kwargs):
        self.order.append("answer_callback_query")
        self.calls.append(("answer_callback_query", args, kwargs))
        return True


class FakeRepo:
    async def recent_runs(self, limit=5):
        return []

    async def count_jobs_by_status(self):
        return {"new": 2}


class FakePipeline:
    def __init__(self, owner_id: int = 42, wait: asyncio.Event | None = None) -> None:
        self.settings = type("Settings", (), {"owner_user_id": owner_id})()
        self.repo = FakeRepo()
        self.calls: list[tuple] = []
        self.wait = wait

    async def run_check(self, trigger, lookback_override=None):
        self.calls.append((trigger, lookback_override))
        if self.wait is not None:
            await self.wait.wait()
        return RunStats()


def message_update(sender_id: int, text: str = "/check") -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": 5,
            "from": {"id": sender_id},
            "chat": {"id": 99},
            "text": text,
        },
    }


def callback_update(sender_id: int, data: str = "check:24h") -> dict:
    return {
        "update_id": 2,
        "callback_query": {
            "id": "callback-1",
            "from": {"id": sender_id},
            "data": data,
            "message": {"message_id": 5, "chat": {"id": 99}},
        },
    }


@pytest.mark.asyncio
async def test_non_owner_message_has_no_outgoing_call() -> None:
    bot = FakeBot()
    await handle_update(message_update(7), bot, FakePipeline(owner_id=42))
    assert bot.calls == []


@pytest.mark.asyncio
async def test_whoami_works_for_non_owner() -> None:
    bot = FakeBot()
    await handle_update(message_update(7, "/whoami"), bot, FakePipeline(owner_id=42))
    assert "7" in bot.calls[0][1][1]


@pytest.mark.asyncio
async def test_owner_check_triggers_pipeline() -> None:
    bot = FakeBot()
    pipeline = FakePipeline()
    await handle_update(message_update(42), bot, pipeline)
    assert pipeline.calls == [("button", None)]
    assert bot.calls[0][1][1] == "Checking…"


@pytest.mark.asyncio
async def test_callback_answers_before_running() -> None:
    order: list[str] = []
    bot = FakeBot(order)
    pipeline = FakePipeline()
    await handle_update(callback_update(42), bot, pipeline)
    assert order[:2] == ["answer_callback_query", "send_message"]
    assert pipeline.calls[0][1].total_seconds() == 24 * 60 * 60


@pytest.mark.asyncio
async def test_webhook_rejects_wrong_or_missing_secret() -> None:
    app.state.webhook_secret = "expected"
    app.state.bot_api = FakeBot()
    app.state.pipeline = FakePipeline()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        missing = await client.post("/webhook", json={})
        wrong = await client.post("/webhook", headers={"X-Telegram-Bot-Api-Secret-Token": "bad"})
    assert missing.status_code == 403
    assert wrong.status_code == 403


@pytest.mark.asyncio
async def test_webhook_returns_before_background_pipeline_finishes() -> None:
    finished = asyncio.Event()
    bot = FakeBot()
    pipeline = FakePipeline(wait=finished)
    app.state.webhook_secret = "expected"
    app.state.bot_api = bot
    app.state.pipeline = pipeline
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "expected"},
            json=message_update(42),
        )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    await asyncio.sleep(0)
    assert pipeline.calls == [("button", None)]
    finished.set()
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_malformed_json_returns_ok() -> None:
    app.state.webhook_secret = "expected"
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "expected"},
            content=b"{not json",
        )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
