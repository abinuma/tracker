"""Interactively generate a Telegram StringSession."""

import argparse
import getpass
import os

from telethon import TelegramClient
from telethon.sessions import StringSession


def parse_args() -> argparse.Namespace:
    """Parse command-line options without requiring credentials for help."""

    parser = argparse.ArgumentParser(description="Generate a Telegram StringSession locally.")
    parser.add_argument("--api-id", type=int, help="Telegram API ID; defaults to TG_API_ID")
    parser.add_argument("--api-hash", help="Telegram API hash; defaults to TG_API_HASH")
    return parser.parse_args()


def main() -> None:
    """Run Telethon's interactive login and print the session once."""

    args = parse_args()
    api_id = args.api_id or int(os.environ.get("TG_API_ID") or input("Telegram API ID: "))
    api_hash = (
        args.api_hash or os.environ.get("TG_API_HASH") or getpass.getpass("Telegram API hash: ")
    )
    with TelegramClient(StringSession(), api_id, api_hash) as client:
        client.start()
        print("Treat this like a password. Do not commit or share it.")
        print(client.session.save())


if __name__ == "__main__":
    main()
