"""Telegram update handlers with owner-only access control."""

import logging
from datetime import timedelta
from typing import Any

from tracker.bot.keyboards import main_keyboard
from tracker.bot.telegram_api import BotApi
from tracker.pipeline import Pipeline, RunStats

logger = logging.getLogger(__name__)


def _sender_id(update: dict[str, Any]) -> int | None:
    """Extract the sender ID from a message or callback update."""

    message = update.get("message") or update.get("callback_query", {}).get("message") or {}
    sender = update.get("callback_query", {}).get("from") or message.get("from") or {}
    value = sender.get("id")
    return int(value) if value is not None else None


def _chat_id(update: dict[str, Any]) -> int | None:
    """Extract the target chat ID from a message or callback update."""

    message = update.get("message") or update.get("callback_query", {}).get("message") or {}
    value = (message.get("chat") or {}).get("id")
    return int(value) if value is not None else None


def _command(update: dict[str, Any]) -> str | None:
    """Return the normalized command without a bot username suffix."""

    text = (update.get("message") or {}).get("text", "")
    if not text.startswith("/"):
        return None
    return text.split(maxsplit=1)[0].split("@", maxsplit=1)[0].lower()


async def handle_update(update: dict[str, Any], bot: BotApi, pipeline: Pipeline) -> None:
    """Handle one Telegram update without allowing non-owners to trigger work."""

    sender_id = _sender_id(update)
    chat_id = _chat_id(update)
    if chat_id is None:
        return

    command = _command(update)
    if command == "/whoami":
        if sender_id is not None:
            await bot.send_message(chat_id, f"Your Telegram user ID is {sender_id}.")
        return
    if sender_id != pipeline.settings.owner_user_id:
        logger.debug("Ignoring update from non-owner sender %s", sender_id)
        return

    if command in {"/start", "/help"}:
        await bot.send_message(
            chat_id,
            "Job Tracker\n\nUse Check now to scan your configured channels.\n"
            "The first check after idle may take a little longer.",
            reply_markup=main_keyboard(),
        )
        return
    if command == "/status":
        await _send_status(chat_id, bot, pipeline)
        return
    if command == "/check":
        await _run_check(chat_id, bot, pipeline, None)
        return

    callback = update.get("callback_query")
    if callback:
        await bot.answer_callback_query(str(callback.get("id", "")))
        data = callback.get("data")
        if data == "check:new":
            await _run_check(chat_id, bot, pipeline, None)
        elif data == "check:24h":
            await _run_check(chat_id, bot, pipeline, timedelta(hours=24))


async def _run_check(
    chat_id: int, bot: BotApi, pipeline: Pipeline, lookback_override: timedelta | None
) -> RunStats:
    """Acknowledge a check and run it, reporting lock contention."""

    await bot.send_message(chat_id, "Checking…")
    stats = await pipeline.run_check("button", lookback_override=lookback_override)
    if stats.skipped:
        await bot.send_message(chat_id, "A check is already running.")
    return stats


async def _send_status(chat_id: int, bot: BotApi, pipeline: Pipeline) -> None:
    """Send recent run and job-status information."""

    runs = await pipeline.repo.recent_runs(limit=5)
    counts = await pipeline.repo.count_jobs_by_status()
    lines = ["Recent runs:"]
    for run in runs:
        lines.append(f"- {run.started_at}: {run.status} ({run.new_matches} new)")
    lines.append("\nJobs by status:")
    lines.extend(f"- {status}: {count}" for status, count in sorted(counts.items()))
    await bot.send_message(chat_id, "\n".join(lines))
