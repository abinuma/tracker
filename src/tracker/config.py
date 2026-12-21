"""Application settings and configuration-file loaders."""

from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml
from pydantic import BaseModel, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-backed application settings."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    tg_api_id: int
    tg_api_hash: SecretStr
    tg_string_session: SecretStr
    bot_token: SecretStr
    owner_user_id: int
    database_url: str
    test_database_url: str
    webhook_secret: SecretStr
    first_run_lookback_hours: int = 24
    max_messages_per_source: int = 500
    max_matches_per_run: int = 30
    log_level: str = "INFO"
    timezone: str = "UTC"
    anthropic_api_key: SecretStr | None = None
    llm_model: str | None = None


class KeywordConfig(BaseModel):
    """Validated keyword matching configuration."""

    include_any: list[str] = Field(default_factory=list)
    include_all: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    regex_include: list[str] = Field(default_factory=list)
    regex_exclude: list[str] = Field(default_factory=list)
    weights: dict[str, float] = Field(default_factory=dict)
    min_score: float = 1.0


class ChannelRef(BaseModel):
    """A Telegram channel or group reference."""

    ref: str
    label: str


_UNSUPPORTED_ASYNCPG_PARAMS = {"sslmode", "channel_binding"}


def _database_parts(url: str) -> tuple[str, dict[str, str], str]:
    """Return a normalized scheme, query values, and URL without unsupported parameters."""

    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme in {"postgres", "postgresql"}:
        scheme = "postgresql+asyncpg"
    query_items = parse_qsl(parsed.query, keep_blank_values=True)
    query_values = dict(query_items)
    supported_query = [
        (key, value) for key, value in query_items if key.lower() not in _UNSUPPORTED_ASYNCPG_PARAMS
    ]
    clean_url = urlunsplit(
        (scheme, parsed.netloc, parsed.path, urlencode(supported_query), parsed.fragment)
    )
    return clean_url, query_values, scheme


def normalize_database_url(url: str) -> str:
    """Normalize PostgreSQL URL schemes and remove unsupported asyncpg query parameters."""

    normalized, _, _ = _database_parts(url)
    return normalized


def build_engine_args(url: str) -> tuple[str, dict[str, Any]]:
    """Build a normalized URL and SQLAlchemy engine arguments for PostgreSQL."""

    normalized, query_values, _ = _database_parts(url)
    connect_args: dict[str, Any] = {}
    if query_values.get("sslmode", "").lower() == "require":
        connect_args["ssl"] = "require"
    if "-pooler" in (urlsplit(normalized).hostname or "").lower():
        connect_args["statement_cache_size"] = 0
    return normalized, {"connect_args": connect_args} if connect_args else {}


@lru_cache
def get_settings() -> Settings:
    """Load and cache settings from the environment and local `.env` file."""

    return Settings()


def _load_yaml(path: Path) -> Any:
    """Load YAML and convert parser or I/O failures into clear configuration errors."""

    try:
        with path.open("r", encoding="utf-8") as file:
            return yaml.safe_load(file)
    except FileNotFoundError as exc:
        raise ValueError(f"Configuration file not found: {path}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in configuration file {path}: {exc}") from exc


def _validation_error(path: Path, exc: ValidationError) -> ValueError:
    """Format a Pydantic validation error for a configuration file."""

    return ValueError(f"Invalid configuration in {path}: {exc}")


def load_keywords(path: str | Path) -> KeywordConfig:
    """Load and validate keyword configuration from YAML."""

    config_path = Path(path)
    raw = _load_yaml(config_path)
    if not isinstance(raw, dict) or "include_any" not in raw:
        raise ValueError(f"Invalid configuration in {config_path}: missing 'include_any' key")
    try:
        return KeywordConfig.model_validate(raw)
    except ValidationError as exc:
        raise _validation_error(config_path, exc) from exc


def load_channels(path: str | Path) -> list[ChannelRef]:
    """Load and validate the `channels` list from YAML."""

    config_path = Path(path)
    raw = _load_yaml(config_path)
    if not isinstance(raw, dict) or "channels" not in raw:
        raise ValueError(f"Invalid configuration in {config_path}: missing 'channels' key")
    if not isinstance(raw["channels"], list):
        raise ValueError(f"Invalid configuration in {config_path}: 'channels' must be a list")
    try:
        return [ChannelRef.model_validate(item) for item in raw["channels"]]
    except ValidationError as exc:
        raise _validation_error(config_path, exc) from exc
