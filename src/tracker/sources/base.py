"""Interfaces shared by message sources."""

from datetime import timedelta
from typing import Protocol

from tracker.models_core import FetchResult


class Source(Protocol):
    """A source that fetches messages newer than stored source state."""

    async def fetch(self, states: dict[str, int], lookback: timedelta) -> FetchResult:
        """Fetch messages and return state advances and per-source errors."""
