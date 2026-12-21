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
    phone = input("Telegram phone number (with country code, e.g. +14155550123): ").strip()
    if not phone.startswith("+") or not phone[1:].replace(" ", "").isdigit():
        raise ValueError("Enter a user phone number beginning with +; do not enter a bot token.")
    client = TelegramClient(StringSession(), api_id, api_hash)
    try:
        client.start(phone=phone)
        print("Treat this like a password. Do not commit or share it.")
        print(client.session.save())
    finally:
        client.loop.run_until_complete(client.disconnect())


if __name__ == "__main__":
    main()
