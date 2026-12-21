"""Run one local pipeline check for manual smoke testing."""

import argparse
import asyncio
import getpass
import os
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    """Parse local smoke-test options."""

    parser = argparse.ArgumentParser(description="Run one local Job Tracker check.")
    parser.add_argument(
        "--session",
        default=os.environ.get("TG_LOCAL_STRING_SESSION"),
        help="Separate local Telegram StringSession; defaults to TG_LOCAL_STRING_SESSION",
    )
    return parser.parse_args()


async def main_async(session: str) -> None:
    """Build and run the real pipeline with a separate local Telegram session."""

    from tracker.config import get_settings
    from tracker.pipeline import build_pipeline
    from tracker.sources.telegram_reader import TelegramReader
    from tracker.storage.db import init_db

    settings = get_settings()
    pipeline, bot_api, engine = build_pipeline(settings)
    try:
        await init_db(engine)
        pipeline.source = TelegramReader(
            api_id=settings.tg_api_id,
            api_hash=settings.tg_api_hash.get_secret_value(),
            string_session=session,
            channels=pipeline.source.channels,
            max_messages_per_source=settings.max_messages_per_source,
        )
        stats = await pipeline.run_check("manual")
        print(stats)
    finally:
        await bot_api.aclose()
        await engine.dispose()


def main() -> None:
    """Require a separate local session and run one check."""

    args = parse_args()
    session = args.session or getpass.getpass("Separate local Telegram StringSession: ")
    os.environ["TG_STRING_SESSION"] = session
    src_path = str(Path(__file__).resolve().parents[1] / "src")
    if src_path not in sys.path:
        sys.path.insert(0, src_path)
    asyncio.run(main_async(args.session))


if __name__ == "__main__":
    main()
