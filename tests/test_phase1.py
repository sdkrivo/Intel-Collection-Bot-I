"""Phase 1 acceptance tests — Scaffold & Config.

Run with: pytest tests/test_phase1.py -v
"""
from __future__ import annotations
import yaml
import pytest
from typer.testing import CliRunner

from intel.cli import app
from intel import config as cfg

runner = CliRunner()


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def reset_config_cache(monkeypatch):
    """Ensure config cache is clear before every test."""
    monkeypatch.setattr(cfg, "_config_cache", None)


@pytest.fixture
def valid_config_dir(tmp_path):
    """Create a tmp dir with a valid config.yaml and patch PROJECT_ROOT."""
    data = {
        "anthropic_api_key": "sk-test-abc123",
        "db_path": "data/intel.db",
        "chromadb_path": "data/chromadb",
        "outputs_path": "outputs",
        "max_tokens_per_run": 50000,
        "llm_model": "claude-haiku-4-5-20251001",
        "embedding_model": "all-MiniLM-L6-v2",
        "spacy_model": "en_core_web_sm",
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(data), encoding="utf-8")
    return tmp_path


# ── Acceptance tests ──────────────────────────────────────────────────────────

def test_help_exits_zero():
    """python -m intel.cli --help exits 0 and lists all top-level commands."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    output = result.output.lower()
    assert "run" in output
    assert "manage" in output
    assert "query" in output
    assert "status" in output


def test_help_lists_manage_subcommands():
    """manage --help shows all manage subcommands."""
    result = runner.invoke(app, ["manage", "--help"])
    assert result.exit_code == 0
    output = result.output.lower()
    assert "init" in output
    assert "add-source" in output
    assert "add-account" in output
    assert "add-watchlist" in output
    assert "list-sources" in output


def test_run_full_executes_pipeline(valid_config_dir, monkeypatch):
    """python -m intel.cli run --full runs the pipeline and exits 0 (Phase 3+)."""
    monkeypatch.setattr(cfg, "PROJECT_ROOT", valid_config_dir)
    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code == 0
    assert "Run complete" in result.output


def test_missing_config_file_raises_clear_error(tmp_path, monkeypatch):
    """Running any command when config.yaml is absent prints a clear error."""
    monkeypatch.setattr(cfg, "PROJECT_ROOT", tmp_path)
    # No config.yaml created in tmp_path
    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code != 0
    assert "config.yaml" in result.output


def test_missing_required_key_raises_validation_error(tmp_path, monkeypatch):
    """A config.yaml that lacks anthropic_api_key causes a validation error."""
    data = {
        # anthropic_api_key intentionally absent
        "db_path": "data/intel.db",
        "chromadb_path": "data/chromadb",
        "outputs_path": "outputs",
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(data), encoding="utf-8")
    monkeypatch.setattr(cfg, "PROJECT_ROOT", tmp_path)

    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code != 0
    assert "anthropic_api_key" in result.output


def test_config_get_max_tokens(valid_config_dir, monkeypatch):
    """config.get('max_tokens_per_run') returns 50000."""
    monkeypatch.setattr(cfg, "PROJECT_ROOT", valid_config_dir)
    assert cfg.get("max_tokens_per_run") == 50000


def test_config_get_default_for_missing_key(valid_config_dir, monkeypatch):
    """config.get('nonexistent_key', 'default') returns 'default'."""
    monkeypatch.setattr(cfg, "PROJECT_ROOT", valid_config_dir)
    cfg.load_config()
    assert cfg.get("nonexistent_key", "default") == "default"


def test_config_get_none_default_for_missing_key(valid_config_dir, monkeypatch):
    """config.get('nonexistent_key') returns None when no default given."""
    monkeypatch.setattr(cfg, "PROJECT_ROOT", valid_config_dir)
    cfg.load_config()
    assert cfg.get("nonexistent_key") is None


def test_load_config_returns_dict(valid_config_dir, monkeypatch):
    """load_config() returns a dict."""
    monkeypatch.setattr(cfg, "PROJECT_ROOT", valid_config_dir)
    result = cfg.load_config()
    assert isinstance(result, dict)
    assert result["anthropic_api_key"] == "sk-test-abc123"


def test_config_file_not_found_raises_file_not_found(tmp_path, monkeypatch):
    """load_config() raises FileNotFoundError with helpful message when file is absent."""
    monkeypatch.setattr(cfg, "PROJECT_ROOT", tmp_path)
    with pytest.raises(FileNotFoundError) as exc_info:
        cfg.load_config()
    assert "config.yaml" in str(exc_info.value)


def test_empty_required_key_raises_value_error(tmp_path, monkeypatch):
    """load_config() raises ValueError when a required key is present but empty."""
    data = {
        "anthropic_api_key": "",  # present but empty
        "db_path": "data/intel.db",
        "chromadb_path": "data/chromadb",
        "outputs_path": "outputs",
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(data), encoding="utf-8")
    monkeypatch.setattr(cfg, "PROJECT_ROOT", tmp_path)
    with pytest.raises(ValueError) as exc_info:
        cfg.load_config()
    assert "anthropic_api_key" in str(exc_info.value)
