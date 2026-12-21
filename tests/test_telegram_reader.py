import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from telethon.errors import ChannelPrivateError, FloodWaitError, SessionRevokedError

from tracker.config import ChannelRef
from tracker.models_core import FetchResult
from tracker.sources.telegram_reader import SessionInvalidError, TelegramReader


class FakeClient:
    def __init__(self, entities: dict[str, object], messages: dict[int, list[object]]) -> None:
        self.entities = entities
        self.messages = messages
        self.iter_calls: list[tuple[object, dict[str, object]]] = []
        self.dialog_calls = 0
        self.connected = False
        self.disconnected = False

    async def connect(self) -> None:
        self.connected = True

    async def disconnect(self) -> None:
        self.disconnected = True

    async def is_user_authorized(self) -> bool:
        return True

    async def get_dialogs(self) -> list[object]:
        self.dialog_calls += 1
        return []

    async def get_entity(self, ref: str) -> object:
        entity = self.entities[ref]
        if isinstance(entity, BaseException):
            raise entity
        return entity

    def iter_messages(self, entity: object, **kwargs: object):
        self.iter_calls.append((entity, kwargs))
        call_number = len(self.iter_calls)

        async def iterator():
            items = self.messages.get(entity.id, [])
            if call_number > 1 and items and isinstance(items[0], FloodWaitError):
                items = items[1:]
            for message in items:
                if isinstance(message, BaseException):
                    raise message
                yield message

        return iterator()


def entity(entity_id: int, username: str | None = None, is_channel: bool = True) -> object:
    return SimpleNamespace(id=entity_id, username=username, is_channel=is_channel)


def message(message_id: int, text: str | None, action: object = None) -> object:
    return SimpleNamespace(
        id=message_id,
        message=text,
        action=action,
        date=datetime(2026, 1, 1, 12, tzinfo=UTC),
    )


def make_reader(client: FakeClient, channels: list[ChannelRef]) -> TelegramReader:
    return TelegramReader(
        api_id=1,
        api_hash="hash",
        string_session="",
        channels=channels,
        max_messages_per_source=25,
        client_factory=lambda *_args: client,
    )


@pytest.mark.asyncio
async def test_first_run_uses_lookback_arguments() -> None:
    fake = FakeClient({"@jobs": entity(10, "jobs")}, {10: [message(1, "Python role")]})
    reader = make_reader(fake, [ChannelRef(ref="@jobs", label="Jobs")])
    before = datetime.now(UTC)
    result = await reader.fetch({}, timedelta(hours=24))
    after = datetime.now(UTC)

    assert isinstance(result, FetchResult)
    assert result.new_states == {"tg:10": 1}
    assert fake.iter_calls[0][1]["reverse"] is True
    assert fake.iter_calls[0][1]["limit"] == 25
    offset_date = fake.iter_calls[0][1]["offset_date"]
    assert before - timedelta(hours=24) <= offset_date <= after - timedelta(hours=24)


@pytest.mark.asyncio
async def test_subsequent_run_uses_min_id() -> None:
    fake = FakeClient({"@jobs": entity(10, "jobs")}, {10: [message(8, "New role")]})
    reader = make_reader(fake, [ChannelRef(ref="@jobs", label="Jobs")])
    result = await reader.fetch({"tg:10": 7}, timedelta(hours=24))

    assert result.messages[0].message_id == 8
    assert fake.iter_calls[0][1] == {"min_id": 7, "limit": 25, "reverse": True}


@pytest.mark.asyncio
async def test_skipped_messages_still_advance_state() -> None:
    fake = FakeClient(
        {"@jobs": entity(10, "jobs")},
        {10: [message(1, None), message(2, "service", action=object()), message(3, "Role")]},
    )
    result = await make_reader(fake, [ChannelRef(ref="@jobs", label="Jobs")]).fetch(
        {}, timedelta(hours=1)
    )

    assert [item.message_id for item in result.messages] == [3]
    assert result.new_states == {"tg:10": 3}


@pytest.mark.asyncio
async def test_channel_errors_do_not_stop_other_channels() -> None:
    fake = FakeClient(
        {
            "@private": ChannelPrivateError(None),
            "@jobs": entity(10, "jobs"),
        },
        {10: [message(1, "Role")]},
    )
    channels = [
        ChannelRef(ref="@private", label="Private"),
        ChannelRef(ref="@jobs", label="Jobs"),
    ]
    result = await make_reader(fake, channels).fetch({}, timedelta(hours=1))

    assert [item.message_id for item in result.messages] == [1]
    assert result.errors == ["Private: ChannelPrivateError"]


@pytest.mark.asyncio
async def test_short_flood_wait_retries_once(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeClient(
        {"@jobs": entity(10, "jobs")},
        {10: [FloodWaitError(None, capture=2), message(1, "Role")]},
    )
    sleeps: list[int] = []

    async def fake_sleep(seconds: int) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    result = await make_reader(fake, [ChannelRef(ref="@jobs", label="Jobs")]).fetch(
        {}, timedelta(hours=1)
    )

    assert sleeps == [2]
    assert [item.message_id for item in result.messages] == [1]
    assert len(fake.iter_calls) == 2


@pytest.mark.asyncio
async def test_session_errors_map_to_session_invalid() -> None:
    fake = FakeClient({"@jobs": SessionRevokedError(None)}, {})
    reader = make_reader(fake, [ChannelRef(ref="@jobs", label="Jobs")])

    with pytest.raises(SessionInvalidError, match="invalid or revoked"):
        await reader.fetch({}, timedelta(hours=1))
    assert fake.disconnected


@pytest.mark.asyncio
async def test_numeric_refs_load_dialogs_once() -> None:
    fake = FakeClient({"-100": entity(100, "jobs")}, {100: [message(1, "Role")]})
    channels = [ChannelRef(ref="-100", label="Jobs"), ChannelRef(ref="@jobs", label="Jobs")]
    fake.entities["@jobs"] = fake.entities["-100"]
    await make_reader(fake, channels).fetch({}, timedelta(hours=1))
    assert fake.dialog_calls == 1


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (entity(10, "jobs"), "https://t.me/jobs/3"),
        (entity(10, None, True), "https://t.me/c/10/3"),
        (entity(10, None, False), None),
    ],
)
@pytest.mark.asyncio
async def test_link_building(target: object, expected: str | None) -> None:
    fake = FakeClient({"@jobs": target}, {10: [message(3, "Role")]})
    result = await make_reader(fake, [ChannelRef(ref="@jobs", label="Jobs")]).fetch(
        {}, timedelta(hours=1)
    )
    assert result.messages[0].link == expected


def test_reader_source_has_no_telegram_write_operations() -> None:
    source = Path("src/tracker/sources/telegram_reader.py").read_text(encoding="utf-8").lower()
    for forbidden in ("send_message", "join", "leave", "delete", "edit", "forward"):
        assert forbidden not in source
