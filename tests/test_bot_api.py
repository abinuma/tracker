import asyncio
from types import SimpleNamespace

import httpx
import pytest
import respx

from tracker.bot.keyboards import job_keyboard, main_keyboard
from tracker.bot.telegram_api import BotApi, BotApiError, split_text
from tracker.notifiers.telegram_bot import Notifier

TOKEN = "123456789:TEST_TOKEN_VALUE"
API_URL = f"https://api.telegram.org/bot{TOKEN}"


@pytest.mark.asyncio
async def test_send_message_payload_and_result() -> None:
    with respx.mock:
        route = respx.post(f"{API_URL}/sendMessage").mock(
            return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})
        )
        bot = BotApi(TOKEN)
        try:
            result = await bot.send_message(99, "Hello", reply_markup=main_keyboard())
        finally:
            await bot.aclose()
    assert result == [42]
    assert route.calls[0].request.content == (
        b'{"chat_id":99,"text":"Hello","parse_mode":"HTML",'
        b'"reply_markup":{"inline_keyboard":[[{"text":"Check now",'
        b'"callback_data":"check:new"}],[{"text":"Last 24h",'
        b'"callback_data":"check:24h"}]]}}'
    )


@pytest.mark.asyncio
async def test_long_message_is_split() -> None:
    with respx.mock:
        route = respx.post(f"{API_URL}/sendMessage").mock(
            side_effect=[
                httpx.Response(200, json={"ok": True, "result": {"message_id": 1}}),
                httpx.Response(200, json={"ok": True, "result": {"message_id": 2}}),
            ]
        )
        bot = BotApi(TOKEN)
        try:
            result = await bot.send_message(99, "x" * 4001)
        finally:
            await bot.aclose()
    assert result == [1, 2]
    assert all(len(call.request.content) < 4100 for call in route.calls)


@pytest.mark.asyncio
async def test_rate_limit_honours_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    with respx.mock:
        respx.post(f"{API_URL}/getMe").mock(
            side_effect=[
                httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 3}}),
                httpx.Response(200, json={"ok": True, "result": {"id": 7}}),
            ]
        )
        bot = BotApi(TOKEN)
        try:
            result = await bot.get_me()
        finally:
            await bot.aclose()
    assert result == {"id": 7}
    assert sleeps == [3.0]


@pytest.mark.asyncio
async def test_network_error_retries_three_times(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    with respx.mock:
        respx.post(f"{API_URL}/getMe").mock(side_effect=httpx.ConnectError("offline"))
        bot = BotApi(TOKEN)
        try:
            with pytest.raises(BotApiError, match="offline"):
                await bot.get_me()
        finally:
            await bot.aclose()
    assert sleeps == [1, 2]


@pytest.mark.asyncio
async def test_token_is_not_exposed_in_api_errors_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    with respx.mock:
        respx.post(f"{API_URL}/getMe").mock(
            return_value=httpx.Response(
                400, json={"ok": False, "description": f"bad token {TOKEN}"}
            )
        )
        bot = BotApi(TOKEN)
        try:
            with pytest.raises(BotApiError) as error:
                await bot.get_me()
        finally:
            await bot.aclose()
    assert TOKEN not in str(error.value)
    assert TOKEN not in caplog.text


def test_split_text_respects_paragraphs_and_limit() -> None:
    chunks = split_text("a" * 3990 + "\n\n" + "b" * 50)
    assert len(chunks) == 2
    assert all(len(chunk) <= 4000 for chunk in chunks)


def test_keyboards_have_expected_callbacks() -> None:
    assert main_keyboard()["inline_keyboard"][0][0]["callback_data"] == "check:new"
    assert main_keyboard()["inline_keyboard"][1][0]["callback_data"] == "check:24h"
    callbacks = [button["callback_data"] for button in job_keyboard(5)["inline_keyboard"][0]]
    assert callbacks == ["job:save:5", "job:applied:5", "job:ignore:5"]


def test_notifier_escapes_hostile_job_content() -> None:
    job = SimpleNamespace(
        id=5,
        source_title="<source>",
        source_key="source",
        score=2.5,
        matched_terms=["<python>", "&backend"],
        text="<script>alert('&')</script> " + ("word " * 150),
        link='https://example.test/?q="x"&ok=1',
    )
    rendered = Notifier.format_job(job)
    assert "<source>" not in rendered
    assert "&lt;source&gt;" in rendered
    assert "&lt;script&gt;" in rendered
    assert "&amp;backend" in rendered
    assert "…" in rendered.split("\n\n")[1]
    assert "&quot;x&quot;" in rendered


def test_notifier_displays_source_title_instead_of_internal_key() -> None:
    job = SimpleNamespace(
        id=5,
        source_key="tg:3828559894",
        source_title="One Jobs Vacancy",
        score=1.0,
        matched_terms=["python"],
        text="Python developer role",
        link=None,
    )
    rendered = Notifier.format_job(job)
    assert "One Jobs Vacancy" in rendered
    assert "tg:3828559894" not in rendered


@pytest.mark.asyncio
async def test_notifier_stops_after_api_error() -> None:
    class FakeBot:
        def __init__(self) -> None:
            self.calls = 0

        async def send_message(self, *_args, **_kwargs) -> list[int]:
            self.calls += 1
            if self.calls == 2:
                raise BotApiError("failed")
            return [10]

    fake = FakeBot()
    notifier = Notifier(fake)  # type: ignore[arg-type]
    jobs = [
        SimpleNamespace(id=1, source_key="a", score=1, matched_terms=[], text="one")
        for _ in range(3)
    ]
    assert await notifier.send_jobs(1, jobs) == [1]
    assert fake.calls == 2
