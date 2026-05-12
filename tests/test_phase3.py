"""Phase 3 acceptance tests — first vertical slice: RSS → filter → BLUF → output."""
from __future__ import annotations
import json
import time
from datetime import datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

import feedparser as feedparser_module
import anthropic as anthropic_module

from intel import config as cfg
from intel.cli import app

runner = CliRunner()

# ── Shared mock helpers ───────────────────────────────────────────────────────

def _make_feed(*articles):
    """Build a minimal feedparser-compatible feed dict."""
    entries = []
    for title, content in articles:
        e = feedparser_module.FeedParserDict()
        e["title"] = title
        e["summary"] = content
        e["link"] = f"https://example.com/{title[:20].replace(' ', '-')}"
        e["published_parsed"] = time.gmtime()
        entries.append(e)
    feed = feedparser_module.FeedParserDict()
    feed["entries"] = entries
    return feed


MOCK_FEED = _make_feed(
    ("China Taiwan tensions escalate", "China deployed carrier groups near the Taiwan strait. PLA exercises intensified."),
    ("NATO Baltic security summit", "NATO ministers met in Warsaw to discuss Russia sanctions and Baltic posture."),
)
MOCK_BLUF = (
    "China has dramatically escalated military pressure on Taiwan via carrier group deployment. "
    "NATO allies have convened emergency sessions in response to Russian activity. "
    "Sanctions packages are under active discussion."
)


class _MockUsage:
    input_tokens = 80
    output_tokens = 40


class _MockContent:
    def __init__(self, text=MOCK_BLUF):
        self.text = text


class _MockMessage:
    content = [_MockContent()]
    usage = _MockUsage()


class _MockMessages:
    def create(self, **kwargs):
        return _MockMessage()


class _MockAnthropicClient:
    def __init__(self, api_key=""):
        self.messages = _MockMessages()


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    """Fresh DB + patched config + mocked feedparser and Anthropic for every test."""
    db_file = str(tmp_path / "intel.db")
    outputs_dir = str(tmp_path / "outputs")
    config_data = {
        "anthropic_api_key": "test-key",
        "db_path": db_file,
        "chromadb_path": str(tmp_path / "chromadb"),
        "outputs_path": outputs_dir,
        "lookback_hours": 48,
        "max_articles_per_source": 20,
        "max_articles_to_analyse": 30,
        "max_tokens_per_run": 50000,
        "bluf_model": "claude-haiku-4-5-20251001",
        "relevance_threshold": 0.1,
    }
    monkeypatch.setattr(cfg, "_config_cache", config_data)
    monkeypatch.setattr(cfg, "load_config", lambda: config_data)
    monkeypatch.setattr(feedparser_module, "parse", lambda url: MOCK_FEED)
    monkeypatch.setattr(anthropic_module, "Anthropic", _MockAnthropicClient)

    # Seed DB
    from intel.db import init_db, Source, WatchList
    init_db(db_file)
    Source.create(
        name="Test Feed",
        url="https://example.com/feed",
        type="rss",
        created_at=datetime.utcnow(),
    )
    WatchList.create(
        name="Global watch",
        keywords=json.dumps(["China", "Taiwan", "NATO", "Russia", "sanctions"]),
        created_at=datetime.utcnow(),
    )

    yield {"db_file": db_file, "outputs_dir": outputs_dir, "config": config_data}

    from intel.db import _db
    if not _db.is_closed():
        _db.close()


# ── Acceptance tests ──────────────────────────────────────────────────────────

def test_run_full_creates_md_file(isolated_env):
    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code == 0, result.output
    outputs = Path(isolated_env["outputs_dir"])
    md_files = list(outputs.glob("*.md"))
    assert md_files, "No .md file found in outputs/"


def test_output_contains_bluf_section(isolated_env):
    runner.invoke(app, ["run", "--full"])
    outputs = Path(isolated_env["outputs_dir"])
    md_file = next(outputs.glob("*.md"))
    content = md_file.read_text(encoding="utf-8")
    assert "## Global watch" in content
    assert len(content) > 200


def test_runs_log_has_valid_jsonl(isolated_env):
    runner.invoke(app, ["run", "--full"])
    log_file = Path(isolated_env["outputs_dir"]) / "runs.log"
    assert log_file.exists()
    line = log_file.read_text(encoding="utf-8").strip().splitlines()[0]
    entry = json.loads(line)
    assert entry["status"] == "done"
    assert entry["mode"] == "full"
    assert entry["articles_collected"] >= 0
    assert "started_at" in entry


def test_second_run_inserts_zero_new_articles(isolated_env):
    r1 = runner.invoke(app, ["run", "--full"])
    r2 = runner.invoke(app, ["run", "--full"])
    assert r1.exit_code == 0, r1.output
    assert r2.exit_code == 0, r2.output
    assert "0 new article(s)" in r2.output


def test_missing_api_key_exits_before_collection(isolated_env, monkeypatch):
    config_no_key = {**isolated_env["config"], "anthropic_api_key": ""}
    monkeypatch.setattr(cfg, "_config_cache", config_no_key)
    monkeypatch.setattr(cfg, "load_config", lambda: config_no_key)

    collect_called = []
    monkeypatch.setattr(
        feedparser_module, "parse",
        lambda url: collect_called.append(url) or MOCK_FEED,
    )

    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code != 0
    assert "anthropic_api_key" in result.output
    assert not collect_called, "feedparser.parse was called despite missing API key"


def test_invalid_source_skipped_run_continues(isolated_env, monkeypatch):
    from intel.db import Source
    Source.create(
        name="Bad Feed",
        url="http://this-is-not-a-real-feed.invalid/rss",
        type="rss",
        created_at=datetime.utcnow(),
    )

    def selective_parse(url):
        if "not-a-real-feed" in url:
            raise ConnectionError("Could not connect")
        return MOCK_FEED

    monkeypatch.setattr(feedparser_module, "parse", selective_parse)

    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code == 0, result.output
    # Good source still produced output
    outputs = Path(isolated_env["outputs_dir"])
    assert list(outputs.glob("*.md")), "Expected .md output even with one bad source"


# ── Unit tests for individual modules ────────────────────────────────────────

def test_compute_hash_deterministic():
    from intel.process.dedup import compute_hash
    h1 = compute_hash("Title", "Content")
    h2 = compute_hash("Title", "Content")
    assert h1 == h2
    assert len(h1) == 64  # SHA256 hex


def test_compute_hash_case_insensitive():
    from intel.process.dedup import compute_hash
    assert compute_hash("TITLE", "CONTENT") == compute_hash("title", "content")


def test_keyword_score_partial_match(isolated_env):
    from intel.process.filter import keyword_score
    from intel.db import WatchList
    wls = list(WatchList.select())
    article = {"title": "China military exercise", "content": "PLA conducts exercises near Taiwan."}
    score, ids = keyword_score(article, wls)
    assert score > 0.0
    assert ids  # at least one watch list matched


def test_filter_articles_returns_sorted(isolated_env):
    from intel.process.filter import filter_articles
    articles = [
        {"title": "China Taiwan crisis", "content": "China Taiwan NATO Russia sanctions"},
        {"title": "Weather report", "content": "Sun and rain forecast for the week."},
        {"title": "NATO Russia tensions", "content": "NATO imposed sanctions on Russia."},
    ]
    result = filter_articles(articles, threshold=0.05)
    assert len(result) >= 2
    scores = [a["relevance_score"] for a in result]
    assert scores == sorted(scores, reverse=True)


def test_token_budget_blocks_over_limit():
    from intel.analyse.bluf import TokenBudget
    budget = TokenBudget(100)
    budget.used = 95
    assert not budget.check(10)
    assert budget.check(5)


def test_log_run_appends_jsonl(isolated_env):
    from intel.db import init_db, Run
    from intel.deliver.runlog import log_run
    init_db(isolated_env["db_file"])
    run = Run.create(
        mode="full",
        started_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
        articles_collected=5,
        articles_filtered=3,
        tokens_used=120,
        estimated_cost_usd=0.00003,
        status="done",
    )
    log_run(run)
    log_file = Path(isolated_env["outputs_dir"]) / "runs.log"
    entry = json.loads(log_file.read_text().strip())
    assert entry["articles_collected"] == 5
    assert entry["status"] == "done"
