"""Logging configuration."""

import logging


def setup_logging(level: str) -> None:
    """Configure timestamped application logging without exposing HTTP secrets."""

    log_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(level=log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for logger_name in ("httpx", "httpcore", "telethon"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)
