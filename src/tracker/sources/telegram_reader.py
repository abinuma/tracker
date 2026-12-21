"""Read Telegram channels and groups through a read-only user session."""

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from telethon import TelegramClient
from telethon.errors import (
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    ChannelPrivateError,
    ChatAdminRequiredError,
    FloodWaitError,
    PeerIdInvalidError,
    SessionRevokedError,
    UserBannedInChannelError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)
from telethon.sessions import StringSession

from tracker.config import ChannelRef
from tracker.models_core import FetchResult, RawMessage


class SessionInvalidError(RuntimeError):
    """The configured Telegram session cannot be used."""


_SESSION_ERRORS = (AuthKeyUnregisteredError, SessionRevokedError, AuthKeyDuplicatedError)
_CHANNEL_ERRORS = (
    ChannelPrivateError,
    ChatAdminRequiredError,
    PeerIdInvalidError,
    UserBannedInChannelError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)


class TelegramReader:
    """Fetch new messages from configured Telegram channels and groups."""

    def __init__(
        self,
        api_id: int,
        api_hash: str,
        string_session: str,
        channels: list[ChannelRef],
        max_messages_per_source: int,
        client_factory: Callable[..., TelegramClient] = TelegramClient,
    ) -> None:
        """Configure a reader; no network connection is made during construction."""

        self.api_id = api_id
        self.api_hash = api_hash
        self.string_session = string_session
        self.channels = channels
        self.max_messages_per_source = max_messages_per_source
        self.client_factory = client_factory

    async def fetch(self, states: dict[str, int], lookback: timedelta) -> FetchResult:
        """Fetch recent or previously unseen messages with per-channel isolation."""

        now_utc = datetime.now(UTC)
        client = self.client_factory(StringSession(self.string_session), self.api_id, self.api_hash)
        messages: list[RawMessage] = []
        new_states: dict[str, int] = {}
        errors: list[str] = []
        try:
            await client.connect()
            if not await client.is_user_authorized():
                raise SessionInvalidError("Telegram session is not authorized")

            if any(self._is_numeric_ref(channel.ref) for channel in self.channels):
                await client.get_dialogs()

            for channel in self.channels:
                try:
                    channel_messages, source_key, highest_id = await self._fetch_channel_with_retry(
                        client, channel, states, now_utc, lookback
                    )
                    messages.extend(channel_messages)
                    if highest_id is not None:
                        new_states[source_key] = highest_id
                except _SESSION_ERRORS as exc:
                    raise SessionInvalidError("Telegram session is invalid or revoked") from exc
                except SessionInvalidError:
                    raise
                except _CHANNEL_ERRORS as exc:
                    errors.append(f"{channel.label}: {type(exc).__name__}")
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{channel.label}: {type(exc).__name__}: {exc}")
        finally:
            await client.disconnect()
        return FetchResult(messages=messages, new_states=new_states, errors=errors)

    async def _fetch_channel_with_retry(
        self,
        client: TelegramClient,
        channel: ChannelRef,
        states: dict[str, int],
        now_utc: datetime,
        lookback: timedelta,
    ) -> tuple[list[RawMessage], str, int | None]:
        """Resolve and fetch one channel, retrying one short flood wait."""

        entity = await client.get_entity(channel.ref)
        source_key = f"tg:{entity.id}"
        for attempt in range(2):
            try:
                fetched, highest_id = await self._fetch_channel(
                    client, entity, channel.label, source_key, states, now_utc, lookback
                )
                return fetched, source_key, highest_id
            except FloodWaitError as exc:
                if attempt == 0 and exc.seconds <= 60:
                    await asyncio.sleep(exc.seconds)
                    continue
                raise
        raise RuntimeError("unreachable flood-wait retry state")

    async def _fetch_channel(
        self,
        client: TelegramClient,
        entity: Any,
        title: str,
        source_key: str,
        states: dict[str, int],
        now_utc: datetime,
        lookback: timedelta,
    ) -> tuple[list[RawMessage], int | None]:
        """Fetch one channel attempt and normalize its messages."""

        last_id = states.get(source_key)
        if last_id is not None:
            iterator = client.iter_messages(
                entity,
                min_id=last_id,
                limit=self.max_messages_per_source,
                reverse=True,
            )
        else:
            iterator = client.iter_messages(
                entity,
                reverse=True,
                offset_date=now_utc - lookback,
                limit=self.max_messages_per_source,
            )

        messages: list[RawMessage] = []
        highest_id: int | None = None
        async for message in self._as_async_iterator(iterator):
            message_id = getattr(message, "id", None)
            if message_id is None:
                continue
            highest_id = max(highest_id or message_id, message_id)
            if not getattr(message, "message", None) or getattr(message, "action", None):
                continue
            message_date = self._as_utc(getattr(message, "date", now_utc))
            messages.append(
                RawMessage(
                    source_key=source_key,
                    source_title=title,
                    message_id=message_id,
                    text=message.message,
                    date=message_date,
                    link=self._build_link(entity, message_id),
                )
            )
        return messages, highest_id

    @staticmethod
    async def _as_async_iterator(iterator: Any) -> AsyncIterator[Any]:
        """Adapt an async iterator returned by Telethon or a test fake."""

        async for item in iterator:
            yield item

    @staticmethod
    def _is_numeric_ref(ref: str) -> bool:
        """Return whether a configured reference is a numeric Telegram ID."""

        return ref.lstrip("-").isdigit()

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        """Normalize a message datetime to timezone-aware UTC."""

        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    @staticmethod
    def _build_link(entity: Any, message_id: int) -> str | None:
        """Build a public/private channel link, or no link for a basic group."""

        username = getattr(entity, "username", None)
        if username:
            return f"https://t.me/{username}/{message_id}"
        if getattr(entity, "is_channel", False) or entity.__class__.__name__ == "Channel":
            return f"https://t.me/c/{entity.id}/{message_id}"
        return None
