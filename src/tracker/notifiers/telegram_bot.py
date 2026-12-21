"""Formatting and delivery policy for Telegram job notifications."""

import html
from collections.abc import Mapping, Sequence
from typing import Any

from tracker.bot.telegram_api import BotApi, BotApiError


class Notifier:
    """Format jobs and send notifications through a BotApi instance."""

    def __init__(self, bot_api: BotApi, max_matches_per_run: int = 30) -> None:
        self.bot_api = bot_api
        self.max_matches_per_run = max_matches_per_run

    @staticmethod
    def format_job(job: Any) -> str:
        """Render one job as escaped Telegram HTML."""

        source_title = html.escape(
            str(getattr(job, "source_title", getattr(job, "source_key", "")))
        )
        terms = html.escape(", ".join(str(term) for term in getattr(job, "matched_terms", [])))
        text = str(getattr(job, "text", "")).strip()
        excerpt = text[:600]
        if len(text) > 600:
            boundary = excerpt.rfind(" ")
            if boundary > 0:
                excerpt = excerpt[:boundary]
            excerpt += "…"
        excerpt = html.escape(excerpt)
        link = getattr(job, "link", None)
        link_text = html.escape(str(link), quote=True) if link else ""
        return (
            f"🎯 <b>{source_title}</b>  (score {float(getattr(job, 'score', 0.0)):.1f})\n"
            f"Matched: {terms}\n\n{excerpt}\n\n{link_text}"
        )

    async def send_jobs(self, chat_id: int | str, jobs: Sequence[Any]) -> list[int]:
        """Send jobs in order and stop after the first BotApiError."""

        sent_ids: list[int] = []
        visible_jobs = list(jobs[: self.max_matches_per_run])
        for job in visible_jobs:
            try:
                sent_ids.extend(
                    await self.bot_api.send_message(
                        chat_id, self.format_job(job), reply_markup=self._job_keyboard(job)
                    )
                )
            except BotApiError:
                break
        remaining = len(jobs) - len(visible_jobs)
        if remaining and len(sent_ids) == len(visible_jobs):
            try:
                sent_ids.extend(
                    await self.bot_api.send_message(
                        chat_id, f"+{remaining} more waiting – press Check again."
                    )
                )
            except BotApiError:
                pass
        return sent_ids

    async def send_summary(self, chat_id: int | str, stats: Mapping[str, Any]) -> list[int]:
        """Send run totals and any per-source errors."""

        text = (
            f"Checked {stats.get('sources_checked', 0)} channels, "
            f"scanned {stats.get('messages_scanned', 0)} messages, "
            f"{stats.get('new_matches', 0)} new matches."
        )
        errors = stats.get("errors", [])
        if errors:
            error_lines = "\n".join(f"• {html.escape(str(error))}" for error in errors)
            text += "\n\nSource errors:\n" + error_lines
        return await self.bot_api.send_message(chat_id, text)

    async def send_alert(self, chat_id: int | str, text: str) -> list[int]:
        """Send an escaped failure alert."""

        return await self.bot_api.send_message(chat_id, html.escape(text))

    @staticmethod
    def _job_keyboard(job: Any) -> dict[str, list[list[dict[str, str]]]]:
        """Build a job status keyboard without coupling to the SQLAlchemy model."""

        job_id = int(getattr(job, "id", 0))
        return {
            "inline_keyboard": [
                [
                    {"text": "Save", "callback_data": f"job:save:{job_id}"},
                    {"text": "Applied", "callback_data": f"job:applied:{job_id}"},
                    {"text": "Ignore", "callback_data": f"job:ignore:{job_id}"},
                ]
            ]
        }
