"""List joined Telegram channels and groups for local configuration."""

import argparse
import getpass
import os

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.types import Channel, Chat


def parse_args() -> argparse.Namespace:
    """Parse command-line options without requiring credentials for help."""

    parser = argparse.ArgumentParser(description="List joined Telegram channels and groups.")
    parser.add_argument("--api-id", type=int, help="Telegram API ID; defaults to TG_API_ID")
    parser.add_argument("--api-hash", help="Telegram API hash; defaults to TG_API_HASH")
    parser.add_argument(
        "--session", dest="string_session", help="StringSession; defaults to TG_STRING_SESSION"
    )
    return parser.parse_args()


def main() -> None:
    """Print IDs and labels without changing Telegram state."""

    args = parse_args()
    api_id = args.api_id or int(os.environ.get("TG_API_ID") or input("Telegram API ID: "))
    api_hash = (
        args.api_hash or os.environ.get("TG_API_HASH") or getpass.getpass("Telegram API hash: ")
    )
    string_session = (
        args.string_session
        or os.environ.get("TG_STRING_SESSION")
        or getpass.getpass("Telegram user StringSession from generate_session.py (not BOT_TOKEN): ")
    )
    with TelegramClient(StringSession(string_session), api_id, api_hash) as client:
        dialogs = client.loop.run_until_complete(client.get_dialogs())
        for dialog in dialogs:
            entity = dialog.entity
            if not isinstance(entity, (Channel, Chat)):
                continue
            entity_type = "channel" if isinstance(entity, Channel) else "group"
            username = f"@{entity.username}" if getattr(entity, "username", None) else "-"
            print(f"{entity.id} | {entity_type} | {dialog.title} | {username}")


if __name__ == "__main__":
    main()
