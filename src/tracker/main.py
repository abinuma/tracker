"""FastAPI application entry point and Telegram webhook."""

import asyncio
import hmac
import json
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from tracker.bot.handlers import handle_update
from tracker.config import get_settings
from tracker.logging_setup import setup_logging
from tracker.pipeline import build_pipeline
from tracker.storage.db import init_db

logger = logging.getLogger(__name__)
_background_tasks: set[asyncio.Task[Any]] = set()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create shared database and pipeline resources for the app lifetime."""

    settings = get_settings()
    setup_logging(settings.log_level)
    pipeline, bot_api, engine = build_pipeline(settings)
    await init_db(engine)
    app.state.pipeline = pipeline
    app.state.bot_api = bot_api
    app.state.engine = engine
    app.state.webhook_secret = settings.webhook_secret.get_secret_value()
    try:
        yield
    finally:
        await bot_api.aclose()
        await engine.dispose()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    """Return service health."""

    return {"status": "ok"}


@app.post("/webhook")
async def webhook(request: Request) -> dict[str, bool]:
    """Validate, enqueue, and immediately acknowledge a Telegram update."""

    expected = getattr(request.app.state, "webhook_secret", "")
    provided = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="invalid webhook secret")

    try:
        update = json.loads(await request.body())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"ok": True}
    if not isinstance(update, dict):
        return {"ok": True}

    task = asyncio.create_task(
        _handle_update_task(update, request.app.state.bot_api, request.app.state.pipeline)
    )
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return {"ok": True}


async def _handle_update_task(update: dict[str, Any], bot: Any, pipeline: Any) -> None:
    """Run a background handler and keep exceptions out of the webhook response."""

    try:
        await handle_update(update, bot, pipeline)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unhandled Telegram update task failure")
        try:
            await bot.send_message(
                pipeline.settings.owner_user_id,
                f"Check failed: {str(exc).replace(chr(10), ' ')[:300]}",
            )
        except Exception:  # noqa: BLE001
            logger.exception("Could not send webhook task failure alert")
