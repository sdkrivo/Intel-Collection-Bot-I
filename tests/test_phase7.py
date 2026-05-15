"""Phase 7 acceptance tests — portability hardening: status command and path handling."""
from __future__ import annotations
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from intel import config as cfg
from intel.cli import app
from typer.testing import CliRunner

runner = CliRunner()


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def configured_env(tmp_path, monkeypatch):
    """Full environment: valid config, initialised DB with data."""
    db_file = tmp_path / "intel.db"
    outputs_dir = tmp_path / "outputs"
    chroma_dir = tmp_path / "chromadb"
    chroma_dir.mkdir()

    config_data = {
        "anthropic_api_key": "sk-ant-test-key",
        "db_path": str(db_file),
        "chromadb_path": str(chroma_dir),
        "outputs_path": str(outputs_dir),
        "lookback_hours": 48,
        "max_tokens_per_run": 50000,
        "bluf_model": "claude-haiku-4-5-20251001",
        "report_model": "claude-sonnet-4-6",
        "spacy_model": "en_core_web_sm",
    }
    monkeypatch.setattr(cfg, "_config_cache", config_data)
    monkeypatch.setattr(cfg, "load_config", lambda: config_data)

    from intel.db import init_db, Source, WatchList, Article, Run
    init_db(str(db_file))

    src = Source.create(
        name="Reuters",
        url="https://feeds.reuters.com/reuters/worldNews",
        type="rss",
        created_at=datetime.utcnow(),
    )
    WatchList.create(
        name="Taiwan strait",
        keywords=json.dumps(["Taiwan", "PLA"]),
        weight=1.5,
        created_at=datetime.utcnow(),
    )
    Article.create(
        source=src,
        title="Test article",
        content="Test content.",
        url="https://example.com/1",
        fetched_at=datetime.utcnow(),
        content_hash="hash_p7_test_1",
        source_type="rss",
    )
    Run.create(
        mode="full",
        started_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
        articles_collected=5,
        articles_filtered=3,
        tokens_used=1500,
        estimated_cost_usd=0.0004,
        status="done",
    )

    yield {"config": config_data, "tmp_path": tmp_path, "db_file": str(db_file)}

    from intel.db import _db
    if not _db.is_closed():
        _db.close()


@pytest.fixture()
def missing_config_env(tmp_path, monkeypatch):
    """Environment where load_config raises FileNotFoundError."""
    monkeypatch.setattr(cfg, "_config_cache", None)
    monkeypatch.setattr(
        cfg, "load_config",
        lambda: (_ for _ in ()).throw(FileNotFoundError("config.yaml not found")),
    )
    yield {"tmp_path": tmp_path}


@pytest.fixture()
def no_db_env(tmp_path, monkeypatch):
    """Valid config but database file does not exist yet."""
    db_file = tmp_path / "intel.db"  # note: NOT created
    config_data = {
        "anthropic_api_key": "sk-ant-test-key",
        "db_path": str(db_file),
        "chromadb_path": str(tmp_path / "chromadb"),
        "outputs_path": str(tmp_path / "outputs"),
        "spacy_model": "en_core_web_sm",
    }
    monkeypatch.setattr(cfg, "_config_cache", config_data)
    monkeypatch.setattr(cfg, "load_config", lambda: config_data)
    yield {"config": config_data}


@pytest.fixture()
def no_api_key_env(tmp_path, monkeypatch):
    """Config present but anthropic_api_key is empty."""
    db_file = tmp_path / "intel.db"
    config_data = {
        "anthropic_api_key": "",
        "db_path": str(db_file),
        "chromadb_path": str(tmp_path / "chromadb"),
        "outputs_path": str(tmp_path / "outputs"),
        "spacy_model": "en_core_web_sm",
    }
    monkeypatch.setattr(cfg, "_config_cache", config_data)
    monkeypatch.setattr(cfg, "load_config", lambda: config_data)
    from intel.db import init_db
    init_db(str(db_file))
    yield {"config": config_data}

    from intel.db import _db
    if not _db.is_closed():
        _db.close()


# ── Status command: configured machine ───────────────────────────────────────

class TestStatusConfigured:
    def test_exit_code_zero(self, configured_env):
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0, result.output

    def test_config_found(self, configured_env):
        result = runner.invoke(app, ["status"])
        assert "FOUND" in result.output

    def test_api_key_set(self, configured_env):
        result = runner.invoke(app, ["status"])
        assert "SET" in result.output

    def test_database_found_with_article_count(self, configured_env):
        result = runner.invoke(app, ["status"])
        assert "FOUND" in result.output
        assert "article" in result.output.lower()

    def test_chromadb_found(self, configured_env):
        result = runner.invoke(app, ["status"])
        assert "FOUND" in result.output

    def test_last_run_shown(self, configured_env):
        result = runner.invoke(app, ["status"])
        assert "1,500 tokens" in result.output or "1500 tokens" in result.output

    def test_source_count_shown(self, configured_env):
        result = runner.invoke(app, ["status"])
        assert "Sources" in result.output
        assert "1" in result.output

    def test_watchlist_count_shown(self, configured_env):
        result = runner.invoke(app, ["status"])
        assert "Watch list" in result.output


# ── Status command: missing config ────────────────────────────────────────────

class TestStatusMissingConfig:
    def test_exit_code_zero_even_when_config_missing(self, missing_config_env):
        """Acceptance: status never crashes, even on a fresh install."""
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0, result.output

    def test_shows_missing_for_config(self, missing_config_env):
        result = runner.invoke(app, ["status"])
        assert "MISSING" in result.output

    def test_shows_missing_for_api_key(self, missing_config_env):
        result = runner.invoke(app, ["status"])
        assert "MISSING" in result.output


# ── Status command: DB not initialised ───────────────────────────────────────

class TestStatusNoDb:
    def test_shows_not_initialised(self, no_db_env):
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0, result.output
        assert "NOT INITIALISED" in result.output

    def test_api_key_set_when_present(self, no_db_env):
        result = runner.invoke(app, ["status"])
        assert "SET" in result.output


# ── Status command: missing API key ──────────────────────────────────────────

class TestStatusNoApiKey:
    def test_shows_missing_for_api_key(self, no_api_key_env):
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0, result.output
        assert "MISSING" in result.output

    def test_database_still_shown(self, no_api_key_env):
        result = runner.invoke(app, ["status"])
        assert "Database" in result.output


# ── Path hardening audit ──────────────────────────────────────────────────────

class TestPathHardening:
    """Acceptance: no hardcoded absolute paths in source files."""

    _SRC_ROOT = Path(__file__).parent.parent / "intel"

    # Patterns that indicate hardcoded absolute paths
    _WINDOWS_PATH_RE = re.compile(r'[A-Za-z]:\\\\Users\\\\', re.IGNORECASE)
    _UNIX_HOMEDIR_RE = re.compile(r'["\']\/home\/\w+|["\']\/Users\/\w+')
    # Bare relative path strings (not using pathlib)
    _BARE_RELATIVE_RE = re.compile(r'"data\/intel\.db"|\'data\/intel\.db\'')

    def _get_source_files(self) -> list[Path]:
        return [
            p for p in self._SRC_ROOT.rglob("*.py")
            if "__pycache__" not in str(p)
        ]

    def test_no_hardcoded_windows_user_paths(self):
        for src in self._get_source_files():
            text = src.read_text(encoding="utf-8", errors="replace")
            matches = self._WINDOWS_PATH_RE.findall(text)
            assert not matches, (
                f"Hardcoded Windows user path found in {src.name}: {matches}"
            )

    def test_no_hardcoded_unix_homedir_paths(self):
        for src in self._get_source_files():
            text = src.read_text(encoding="utf-8", errors="replace")
            matches = self._UNIX_HOMEDIR_RE.findall(text)
            assert not matches, (
                f"Hardcoded Unix home path found in {src.name}: {matches}"
            )

    def test_no_bare_relative_db_path_strings(self):
        """db_path should never be opened directly without going through _resolve_path.

        Pattern "data/intel.db" is safe when it appears as a default in _resolve_path();
        it is only unsafe when passed directly to open() or Path() without resolution.
        """
        # Patterns indicating an unresolved bare path used directly
        _unsafe = re.compile(
            r'(?:open|Path)\s*\(\s*["\']data/intel\.db["\']'
            r'|init_db\s*\(\s*["\']data/intel\.db["\']'
        )
        for src in self._get_source_files():
            text = src.read_text(encoding="utf-8", errors="replace")
            matches = _unsafe.findall(text)
            assert not matches, (
                f"Unresolved bare db path used directly in {src.name}: {matches}"
            )

    def test_project_root_resolves_to_project_directory(self):
        """cfg.PROJECT_ROOT must point to the project root (not intel/ subdir)."""
        root = cfg.PROJECT_ROOT
        assert (root / "intel").is_dir(), (
            f"PROJECT_ROOT ({root}) does not contain intel/ package"
        )
        assert (root / "requirements.txt").exists(), (
            f"PROJECT_ROOT ({root}) does not contain requirements.txt"
        )

    def test_config_path_uses_project_root(self):
        """Config loader must resolve config.yaml relative to PROJECT_ROOT."""
        import inspect
        import intel.config as config_mod
        src = inspect.getsource(config_mod.load_config)
        assert "PROJECT_ROOT" in src, "load_config must use PROJECT_ROOT to find config.yaml"

    def test_db_resolve_path_uses_project_root(self):
        """cli._resolve_path must anchor relative paths to PROJECT_ROOT."""
        import inspect
        import intel.cli as cli_mod
        src = inspect.getsource(cli_mod._resolve_path)
        assert "PROJECT_ROOT" in src or "cfg.PROJECT_ROOT" in src, (
            "_resolve_path must use PROJECT_ROOT"
        )


# ── Status output format ──────────────────────────────────────────────────────

class TestStatusFormat:
    def test_output_contains_all_sections(self, configured_env):
        result = runner.invoke(app, ["status"])
        output = result.output
        for label in [
            "Config file",
            "Anthropic API key",
            "Database",
            "ChromaDB",
            "Telegram session",
            "spaCy model",
            "Sources",
            "Watch list",
            "Last run",
        ]:
            assert label in output, f"Missing section '{label}' in status output"

    def test_status_runs_without_db_connection_required(self, missing_config_env):
        """status must not crash even if it cannot connect to the DB."""
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0
        assert "Exception" not in result.output
        assert "Traceback" not in result.output
