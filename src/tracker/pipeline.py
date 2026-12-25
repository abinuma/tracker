"""Orchestrate fetching, matching, persistence, and notification."""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Protocol

from tracker.bot.telegram_api import BotApi
from tracker.config import Settings, get_settings, load_channels, load_keywords
from tracker.matching.keywords import KeywordMatcher
from tracker.models_core import FetchResult, MatchResult, NewJob
from tracker.notifiers.telegram_bot import Notifier
from tracker.sources.telegram_reader import SessionInvalidError, TelegramReader
from tracker.storage.db import make_engine, make_session_factory
from tracker.storage.repository import Repository

logger = logging.getLogger(__name__)


class SourceLike(Protocol):
    """Fetch interface needed by the pipeline."""

    async def fetch(self, states: dict[str, int], lookback: timedelta) -> FetchResult: ...


class MatcherLike(Protocol):
    """Matching interface needed by the pipeline."""

    def match(self, text: str) -> MatchResult: ...


class RepositoryLike(Protocol):
    """Repository interface needed by the pipeline."""

    async def get_states(self) -> dict[str, int]: ...

    async def save_matches_and_states(
        self, matches: list[NewJob], new_states: dict[str, int], titles: dict[str, str]
    ) -> int: ...

    async def get_unsent_jobs(self, limit: int) -> list[Any]: ...

    async def mark_sent(self, job_ids: list[int]) -> None: ...

    async def try_start_run(self, trigger: str) -> int | None: ...

    async def finish_run(
        self, run_id: int, status: str, stats: dict[str, Any], error: str | None = None
    ) -> None: ...


class NotifierLike(Protocol):
    """Notification interface needed by the pipeline."""

    async def send_jobs(self, chat_id: int, jobs: list[Any]) -> list[int]: ...

    async def send_summary(self, chat_id: int, stats: dict[str, Any]) -> list[int]: ...

    async def send_alert(self, chat_id: int, text: str) -> list[int]: ...


@dataclass
class RunStats:
    """Summary returned by one pipeline invocation."""

    skipped: bool = False
    reason: str | None = None
    sources_checked: int = 0
    messages_scanned: int = 0
    new_matches: int = 0
    sent: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """Return fields in the shape expected by the repository and notifier."""

        return {
            "sources_checked": self.sources_checked,
            "messages_scanned": self.messages_scanned,
            "new_matches": self.new_matches,
            "sent": self.sent,
            "errors": self.errors,
        }


class Pipeline:
    """Coordinate one check at a time across all pipeline stages."""

    def __init__(
        self,
        source: SourceLike,
        matcher: MatcherLike,
        repo: RepositoryLike,
        notifier: NotifierLike,
        settings: Settings | Any,
    ) -> None:
        self.source = source
        self.matcher = matcher
        self.repo = repo
        self.notifier = notifier
        self.settings = settings
        self._lock = asyncio.Lock()
        self._active_run_id: int | None = None

    async def run_check(self, trigger: str, lookback_override: timedelta | None = None) -> RunStats:
        """Run one check, handling failures and always releasing the run lock."""

        if self._lock.locked():
            return RunStats(skipped=True, reason="already running")
        async with self._lock:
            try:
                return await asyncio.wait_for(
                    self._run_check_inner(trigger, lookback_override), timeout=300
                )
            except TimeoutError:
                message = "Check failed: timed out after 5 minutes."
                if self._active_run_id is not None:
                    try:
                        await self.repo.finish_run(self._active_run_id, "error", {}, error=message)
                    except Exception:  # noqa: BLE001
                        logger.exception("Could not finish timed-out pipeline run")
                    self._active_run_id = None
                await self._alert_failure(message)
                return RunStats(errors=[message])
            except Exception as exc:  # noqa: BLE001
                logger.exception("Pipeline check failed")
                message = f"Check failed: {self._safe_reason(exc)}"
                await self._alert_failure(message)
                return RunStats(errors=[self._safe_reason(exc)])

    async def _run_check_inner(self, trigger: str, lookback_override: timedelta | None) -> RunStats:
        """Execute the run, including run-row creation, inside the timeout boundary."""

        run_id: int | None = None
        stats = RunStats()
        try:
            run_id = await self.repo.try_start_run(trigger)
            if run_id is None:
                return RunStats(skipped=True, reason="already running")
            self._active_run_id = run_id

            states = await self.repo.get_states()
            lookback = lookback_override or timedelta(hours=self.settings.first_run_lookback_hours)
            fetch = await self.source.fetch(states, lookback)
            stats.sources_checked = len(fetch.new_states) + len(fetch.errors)
            stats.messages_scanned = len(fetch.messages)
            new_jobs: list[NewJob] = []
            titles: dict[str, str] = {}
            for message in fetch.messages:
                titles[message.source_key] = message.source_title
                result = self.matcher.match(message.text)
                if result.matched:
                    new_jobs.append(
                        NewJob(
                            source_key=message.source_key,
                            message_id=message.message_id,
                            text=message.text,
                            link=message.link,
                            score=result.score,
                            matched_terms=result.included,
                            posted_at=message.date,
                        )
                    )
            stats.new_matches = await self.repo.save_matches_and_states(
                new_jobs, fetch.new_states, titles
            )
            jobs = await self.repo.get_unsent_jobs(limit=self.settings.max_matches_per_run)
            sent_ids = await self.notifier.send_jobs(self.settings.owner_user_id, jobs)
            await self.repo.mark_sent(sent_ids)
            stats.sent = len(sent_ids)
            stats.errors = fetch.errors
            await self.notifier.send_summary(
                self.settings.owner_user_id,
                {**stats.as_dict(), "errors": fetch.errors},
            )
            await self.repo.finish_run(run_id, "ok", stats.as_dict())
            self._active_run_id = None
            return stats
        except SessionInvalidError as exc:
            message = (
                "Telegram session is invalid or revoked – generate a new one "
                "(scripts/generate_session.py)"
            )
            stats.errors.append(str(exc))
            await self.notifier.send_alert(self.settings.owner_user_id, message)
            if run_id is not None:
                await self.repo.finish_run(run_id, "error", stats.as_dict(), error=message)
            self._active_run_id = None
            return stats
        except Exception:
            if run_id is not None:
                try:
                    await self.repo.finish_run(
                        run_id, "error", stats.as_dict(), error="check failed"
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("Could not finish failed pipeline run")
            self._active_run_id = None
            raise

    async def _alert_failure(self, message: str) -> None:
        """Best-effort owner alert for failures before or during a run."""

        try:
            await self.notifier.send_alert(self.settings.owner_user_id, message)
        except Exception:  # noqa: BLE001
            logger.exception("Could not send pipeline failure alert")

    @staticmethod
    def _safe_reason(exc: Exception) -> str:
        """Return a concise failure reason without traceback or credentials."""

        reason = str(exc).replace("\n", " ").strip()
        return reason[:300] or type(exc).__name__


def build_pipeline(settings: Settings | None = None) -> tuple[Pipeline, BotApi, Any]:
    """Build the production pipeline and return it with owned resources."""

    app_settings = settings or get_settings()
    engine = make_engine(app_settings)
    repository = Repository(make_session_factory(engine))
    source = TelegramReader(
        api_id=app_settings.tg_api_id,
        api_hash=app_settings.tg_api_hash.get_secret_value(),
        string_session=app_settings.tg_string_session.get_secret_value(),
        channels=load_channels(Path("config/channels.yaml")),
        max_messages_per_source=app_settings.max_messages_per_source,
    )
    keyword_path = Path("config/keywords.yaml").resolve()
    keyword_config = load_keywords(keyword_path)
    print("KEYWORD FILE:", keyword_path)
    print(
        "APPLICATION TERMS:",
        [
            term
            for term in keyword_config.include_any
            if "application" in term.lower() or term.lower() == "app"
        ],
    )
    matcher = KeywordMatcher(keyword_config)
    print("IN-MEMORY APPLICATION TEST:", matcher.match("Application Deadline"))
    bot_api = BotApi(app_settings.bot_token.get_secret_value())
    notifier = Notifier(bot_api, app_settings.max_matches_per_run)
    return Pipeline(source, matcher, repository, notifier, app_settings), bot_api, engine


async def run_check(trigger: str, lookback_override: timedelta | None = None) -> RunStats:
    """Build the production dependencies, run one check, and release resources."""

    pipeline, bot_api, engine = build_pipeline()
    try:
        return await pipeline.run_check(trigger, lookback_override)
    finally:
        await bot_api.aclose()
        await engine.dispose()
