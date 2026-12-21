"""Small, token-safe asynchronous Telegram Bot API client."""

import asyncio
from collections.abc import Mapping
from typing import Any

import httpx


class BotApiError(RuntimeError):
    """A Telegram Bot API or transport failure with secrets removed."""


def split_text(text: str, max_length: int = 4000) -> list[str]:
    """Split text at paragraph or word boundaries while respecting max length."""

    if max_length < 1:
        raise ValueError("max_length must be positive")
    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_length:
        cut = remaining.rfind("\n\n", 0, max_length + 1)
        separator_length = 2
        if cut <= 0:
            cut = remaining.rfind(" ", 0, max_length + 1)
            separator_length = 1
        if cut <= 0:
            cut = max_length
            separator_length = 0
        chunks.append(remaining[:cut])
        remaining = remaining[cut + separator_length :].lstrip()
    chunks.append(remaining)
    return chunks


class BotApi:
    """Async Telegram Bot API client with bounded retries."""

    def __init__(self, token: str, client: httpx.AsyncClient | None = None) -> None:
        """Create a client; the token is never included in errors or logs."""

        self._token = token
        self._client = client or httpx.AsyncClient(timeout=15.0)
        self._owns_client = client is None
        self._base_url = f"https://api.telegram.org/bot{token}"

    async def aclose(self) -> None:
        """Close the underlying HTTP client when this instance owns it."""

        if self._owns_client:
            await self._client.aclose()

    async def send_message(
        self,
        chat_id: int | str,
        text: str,
        reply_markup: Mapping[str, Any] | None = None,
        parse_mode: str = "HTML",
    ) -> list[int]:
        """Send text, splitting messages longer than Telegram's 4000-character limit."""

        message_ids: list[int] = []
        for chunk in split_text(text):
            result = await self._request(
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": chunk,
                    "parse_mode": parse_mode,
                    **({"reply_markup": reply_markup} if reply_markup is not None else {}),
                },
            )
            message_ids.append(result["message_id"])
        return message_ids

    async def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> bool:
        """Answer a Telegram callback query."""

        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text is not None:
            payload["text"] = text
        return bool(await self._request("answerCallbackQuery", payload))

    async def edit_message_reply_markup(
        self,
        chat_id: int | str,
        message_id: int,
        reply_markup: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any] | bool:
        """Replace the inline keyboard on an existing message."""

        payload: dict[str, Any] = {"chat_id": chat_id, "message_id": message_id}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return await self._request("editMessageReplyMarkup", payload)

    async def set_webhook(
        self,
        url: str,
        secret_token: str,
        allowed_updates: list[str],
        drop_pending_updates: bool = True,
    ) -> bool:
        """Register the webhook URL and allowed update types."""

        result = await self._request(
            "setWebhook",
            {
                "url": url,
                "secret_token": secret_token,
                "allowed_updates": allowed_updates,
                "drop_pending_updates": drop_pending_updates,
            },
        )
        return bool(result)

    async def delete_webhook(self, drop_pending_updates: bool = True) -> bool:
        """Remove the configured webhook."""

        return bool(
            await self._request("deleteWebhook", {"drop_pending_updates": drop_pending_updates})
        )

    async def get_webhook_info(self) -> Mapping[str, Any]:
        """Return webhook status without exposing the bot token."""

        return await self._request("getWebhookInfo", {})

    async def get_me(self) -> Mapping[str, Any]:
        """Return the bot identity returned by Telegram."""

        return await self._request("getMe", {})

    async def _request(self, method: str, payload: Mapping[str, Any]) -> Any:
        """Make a request with bounded transport and rate-limit retries."""

        for attempt in range(3):
            try:
                response = await self._client.post(f"{self._base_url}/{method}", json=payload)
            except httpx.HTTPError as exc:
                if attempt == 2:
                    raise BotApiError(self._safe_error(str(exc))) from exc
                await asyncio.sleep(2**attempt)
                continue

            if response.status_code == 429:
                retry_after = self._retry_after(response)
                if attempt == 2:
                    raise BotApiError("Telegram rate limit exceeded")
                await asyncio.sleep(retry_after)
                continue

            try:
                data = response.json()
            except ValueError as exc:
                raise BotApiError(
                    f"Telegram returned invalid JSON: {response.status_code}"
                ) from exc
            if response.is_error or not data.get("ok", False):
                description = data.get("description", f"HTTP {response.status_code}")
                raise BotApiError(self._safe_error(str(description)))
            return data.get("result")
        raise BotApiError("Telegram request failed")

    @staticmethod
    def _retry_after(response: httpx.Response) -> float:
        """Read a Telegram retry delay without trusting malformed input."""

        try:
            value = response.json().get("parameters", {}).get("retry_after", 1)
            return max(float(value), 0.0)
        except (TypeError, ValueError):
            return 1.0

    def _safe_error(self, message: str) -> str:
        """Remove the bot token from an arbitrary transport/API message."""

        return message.replace(self._token, "[redacted]")
