"""Core data types shared by the tracker pipeline."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class RawMessage:
    """A normalized message read from a source."""

    source_key: str
    source_title: str
    message_id: int
    text: str
    date: datetime
    link: str | None


@dataclass(frozen=True)
class MatchResult:
    """The deterministic result of matching one message against keywords."""

    matched: bool
    score: float
    included: list[str]
    excluded: list[str]


@dataclass
class FetchResult:
    """Messages, state advances, and per-source errors returned by a source."""

    messages: list[RawMessage]
    new_states: dict[str, int]
    errors: list[str]


@dataclass(frozen=True)
class NewJob:
    """A matched job ready to be persisted."""

    source_key: str
    message_id: int
    text: str
    link: str | None
    score: float
    matched_terms: list[str]
    posted_at: datetime
