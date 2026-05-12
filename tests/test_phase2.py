"""Phase 2 acceptance tests — database schema and manage commands."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from intel import config as cfg
from intel.cli import app

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Point config at a fresh temp DB for every test and clean up after."""
    db_file = str(tmp_path / "intel.db")
    config_data = {
        "anthropic_api_key": "test-key",
        "db_path": db_file,
        "chromadb_path": str(tmp_path / "chromadb"),
        "outputs_path": str(tmp_path / "outputs"),
    }
    monkeypatch.setattr(cfg, "_config_cache", config_data)
    monkeypatch.setattr(cfg, "load_config", lambda: config_data)
    yield db_file
    from intel.db import _db
    if not _db.is_closed():
        _db.close()


# ── manage init ───────────────────────────────────────────────────────────────

def test_manage_init_creates_db_file(isolated_db):
    result = runner.invoke(app, ["manage", "init"])
    assert result.exit_code == 0, result.output
    assert Path(isolated_db).exists()


def test_manage_init_idempotent(isolated_db):
    r1 = runner.invoke(app, ["manage", "init"])
    r2 = runner.invoke(app, ["manage", "init"])
    assert r1.exit_code == 0, r1.output
    assert r2.exit_code == 0, r2.output


# ── manage add-source / list-sources ─────────────────────────────────────────

def test_add_source_visible_in_list(isolated_db):
    runner.invoke(app, ["manage", "init"])
    add = runner.invoke(app, [
        "manage", "add-source",
        "--name", "Reuters",
        "--url", "https://feeds.reuters.com/reuters/worldNews",
        "--type", "rss",
    ])
    assert add.exit_code == 0, add.output

    lst = runner.invoke(app, ["manage", "list-sources"])
    assert lst.exit_code == 0, lst.output
    assert "Reuters" in lst.output
    assert "rss" in lst.output
    assert "feeds.reuters.com" in lst.output


def test_list_sources_empty(isolated_db):
    runner.invoke(app, ["manage", "init"])
    result = runner.invoke(app, ["manage", "list-sources"])
    assert result.exit_code == 0
    assert "No sources found" in result.output


# ── manage add-watchlist / list-watchlists ────────────────────────────────────

def test_add_watchlist_visible_in_list(isolated_db):
    runner.invoke(app, ["manage", "init"])
    add = runner.invoke(app, [
        "manage", "add-watchlist",
        "--name", "Taiwan strait",
        "--keywords", "Taiwan,TSMC,strait,PLA",
    ])
    assert add.exit_code == 0, add.output

    lst = runner.invoke(app, ["manage", "list-watchlists"])
    assert lst.exit_code == 0, lst.output
    assert "Taiwan strait" in lst.output
    assert "Taiwan" in lst.output


def test_watchlist_keywords_stored_as_json(isolated_db):
    runner.invoke(app, ["manage", "init"])
    runner.invoke(app, [
        "manage", "add-watchlist",
        "--name", "Test WL",
        "--keywords", "China, Taiwan, PLA",
    ])
    from intel.db import WatchList
    wl = WatchList.get(WatchList.name == "Test WL")
    kws = json.loads(wl.keywords)
    assert kws == ["China", "Taiwan", "PLA"]


def test_watchlist_entity_names_stored_as_json(isolated_db):
    runner.invoke(app, ["manage", "init"])
    runner.invoke(app, [
        "manage", "add-watchlist",
        "--name", "Chip WL",
        "--keywords", "semiconductors",
        "--entity-names", "TSMC,Intel,Samsung",
    ])
    from intel.db import WatchList
    wl = WatchList.get(WatchList.name == "Chip WL")
    ents = json.loads(wl.entity_names)
    assert ents == ["TSMC", "Intel", "Samsung"]


# ── manage add-account / list-accounts ───────────────────────────────────────

def test_add_account_visible_in_list(isolated_db):
    runner.invoke(app, ["manage", "init"])
    add = runner.invoke(app, [
        "manage", "add-account",
        "--platform", "telegram",
        "--handle", "@mod_russia",
        "--display-name", "Russian MoD",
    ])
    assert add.exit_code == 0, add.output

    lst = runner.invoke(app, ["manage", "list-accounts"])
    assert lst.exit_code == 0, lst.output
    assert "Russian MoD" in lst.output
    assert "telegram" in lst.output
    assert "@mod_russia" in lst.output


# ── Article content_hash uniqueness ──────────────────────────────────────────

def test_article_content_hash_unique(isolated_db):
    from peewee import IntegrityError
    from intel.db import init_db, Article

    init_db(isolated_db)
    Article.create(
        title="Test title",
        content="Test content",
        content_hash="deadbeef1234",
        source_type="rss",
        fetched_at=datetime.utcnow(),
    )
    with pytest.raises(IntegrityError):
        Article.create(
            title="Different title",
            content="Different content",
            content_hash="deadbeef1234",  # same hash
            source_type="rss",
            fetched_at=datetime.utcnow(),
        )


# ── Schema completeness ───────────────────────────────────────────────────────

def test_all_tables_created(isolated_db):
    """Verify every table defined in the spec exists after init."""
    import sqlite3
    runner.invoke(app, ["manage", "init"])
    con = sqlite3.connect(isolated_db)
    tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    con.close()
    for expected in ("source", "account", "watchlist", "article", "run", "feedback"):
        assert expected in tables, f"Table '{expected}' missing from DB"


def test_source_url_unique(isolated_db):
    from peewee import IntegrityError
    from intel.db import init_db, Source

    init_db(isolated_db)
    Source.create(name="A", url="https://example.com/feed", type="rss", created_at=datetime.utcnow())
    with pytest.raises(IntegrityError):
        Source.create(name="B", url="https://example.com/feed", type="rss", created_at=datetime.utcnow())
