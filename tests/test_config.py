from pathlib import Path

import pytest

from tracker.config import build_engine_args, load_channels, load_keywords, normalize_database_url


def test_normalize_database_url_accepts_postgres_schemes() -> None:
    assert (
        normalize_database_url("postgres://postgres:secret@localhost:5432/tracker_dev")
        == "postgresql+asyncpg://postgres:secret@localhost:5432/tracker_dev"
    )
    assert (
        normalize_database_url("postgresql://postgres:secret@localhost:5432/tracker_dev")
        == "postgresql+asyncpg://postgres:secret@localhost:5432/tracker_dev"
    )
    assert (
        normalize_database_url("postgresql+asyncpg://postgres:secret@localhost:5432/tracker_dev")
        == "postgresql+asyncpg://postgres:secret@localhost:5432/tracker_dev"
    )


def test_build_engine_args_handles_neon_ssl_and_unsupported_parameters() -> None:
    url, args = build_engine_args(
        "postgresql://user:password@host/db?sslmode=require&channel_binding=require"
    )
    assert url == "postgresql+asyncpg://user:password@host/db"
    assert args == {"connect_args": {"ssl": "require"}}


def test_local_database_url_needs_no_ssl() -> None:
    url, args = build_engine_args(
        "postgresql+asyncpg://postgres:password@localhost:5432/tracker_dev"
    )
    assert url == "postgresql+asyncpg://postgres:password@localhost:5432/tracker_dev"
    assert args == {}


def test_pooler_database_url_disables_asyncpg_statement_cache() -> None:
    url, args = build_engine_args(
        "postgresql://postgres:password@ep-example-pooler.neon.tech/tracker_dev"
    )
    assert url.startswith("postgresql+asyncpg://")
    assert args == {"connect_args": {"statement_cache_size": 0}}


def test_load_keywords_valid(tmp_path: Path) -> None:
    path = tmp_path / "keywords.yaml"
    path.write_text("include_any: [python]\nmin_score: 1.0\n", encoding="utf-8")
    config = load_keywords(path)
    assert config.include_any == ["python"]


def test_load_keywords_missing_key(tmp_path: Path) -> None:
    path = tmp_path / "keywords.yaml"
    path.write_text("exclude: [unpaid]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid configuration"):
        load_keywords(path)


def test_load_channels_valid(tmp_path: Path) -> None:
    path = tmp_path / "channels.yaml"
    path.write_text("channels:\n  - ref: '@example'\n    label: Jobs\n", encoding="utf-8")
    channels = load_channels(path)
    assert channels[0].ref == "@example"


def test_load_channels_wrong_type(tmp_path: Path) -> None:
    path = tmp_path / "channels.yaml"
    path.write_text("channels: not-a-list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="'channels' must be a list"):
        load_channels(path)
