"""Register or delete the Telegram webhook."""

import argparse
import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def parse_args() -> argparse.Namespace:
    """Parse webhook management options."""

    parser = argparse.ArgumentParser(description="Set or delete the Telegram webhook.")
    parser.add_argument("--url", help="Public webhook URL, for example https://host/webhook")
    parser.add_argument("--delete", action="store_true", help="Delete the current webhook")
    return parser.parse_args()


async def main_async(args: argparse.Namespace) -> None:
    """Call Telegram without printing the bot token."""

    from tracker.bot.telegram_api import BotApi

    token = os.environ.get("BOT_TOKEN")
    secret = os.environ.get("WEBHOOK_SECRET")
    if not token:
        raise SystemExit("BOT_TOKEN is required in the environment.")
    if not args.delete and not args.url:
        raise SystemExit("--url is required unless --delete is used.")
    bot = BotApi(token)
    try:
        if args.delete:
            await bot.delete_webhook()
            print("Webhook deleted.")
        else:
            await bot.set_webhook(
                args.url,
                secret or "",
                ["message", "callback_query"],
                drop_pending_updates=True,
            )
            print("Webhook set.")
        info = await bot.get_webhook_info()
        print(f"Webhook URL: {info.get('url', '')}")
        print(f"Pending updates: {info.get('pending_update_count', 0)}")
    finally:
        await bot.aclose()


def main() -> None:
    """Run the webhook command."""

    src_path = str(Path(__file__).resolve().parents[1] / "src")
    if src_path not in sys.path:
        sys.path.insert(0, src_path)
    asyncio.run(main_async(parse_args()))


if __name__ == "__main__":
    main()
