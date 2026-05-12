"""Phase 4 acceptance tests — collection layer expansion."""
from __future__ import annotations
import json
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import feedparser as feedparser_module
import anthropic as anthropic_module
import httpx

from intel import config as cfg
from intel.cli import app
from typer.testing import CliRunner

runner = CliRunner()


# ── Mock helpers ──────────────────────────────────────────────────────────────

class MockResponse:
    def __init__(self, text="", status_code=200, url="https://example.com"):
        self.text = text
        self.status_code = status_code
        self.url = url

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=self)

    def json(self):
        return json.loads(self.text)


def _make_feed(*articles):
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
    ("China Taiwan tensions", "China deployed forces near the Taiwan strait."),
)

MOCK_BLUF = "China escalated pressure on Taiwan. PLA conducted carrier exercises."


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


# ── Shared fixture ────────────────────────────────────────────────────────────

@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    """Fresh DB + patched config + mocked external calls for Phase 4 tests."""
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
        "http_timeout": 10,
        "nitter_instances": ["https://nitter.example.com"],
    }
    monkeypatch.setattr(cfg, "_config_cache", config_data)
    monkeypatch.setattr(cfg, "load_config", lambda: config_data)
    monkeypatch.setattr(feedparser_module, "parse", lambda url: MOCK_FEED)
    monkeypatch.setattr(anthropic_module, "Anthropic", _MockAnthropicClient)
    # Default httpx mock: return 200 OK with empty body for all calls
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: MockResponse("", 200, url))

    from intel.db import init_db, Source, WatchList, Account
    init_db(db_file)
    Source.create(
        name="Test RSS Feed",
        url="https://example.com/rss",
        type="rss",
        created_at=datetime.utcnow(),
    )
    WatchList.create(
        name="Taiwan strait",
        keywords=json.dumps(["Taiwan", "TSMC", "PLA", "strait"]),
        created_at=datetime.utcnow(),
    )

    yield {
        "db_file": db_file,
        "outputs_dir": outputs_dir,
        "config": config_data,
        "tmp_path": tmp_path,
    }

    from intel.db import _db
    if not _db.is_closed():
        _db.close()


# ── GovCollector tests ────────────────────────────────────────────────────────

def test_gov_collector_sets_priority_flag(monkeypatch):
    """GovCollector marks every article with priority_flag=True."""
    listing_html = (
        '<html><body>'
        '<a href="https://example.gov/press/foreign-policy-announcement">'
        'Administration Announces Major Foreign Policy Changes in Pacific Region</a>'
        '</body></html>'
    )
    press_html = (
        '<html><body><main>'
        '<h1>Foreign Policy Statement</h1>'
        '<p>The administration announced significant policy changes regarding Pacific allies '
        'and trade partnerships affecting supply chains across the region.</p>'
        '</main></body></html>'
    )

    call_count = [0]

    def mock_get(url, **kwargs):
        call_count[0] += 1
        text = listing_html if call_count[0] == 1 else press_html
        return MockResponse(text, 200, url)

    monkeypatch.setattr(httpx, "get", mock_get)

    from intel.collect.gov import GovCollector

    source = MagicMock()
    source.id = 1
    source.name = "Example Gov"
    source.url = "https://example.gov/press"

    config = {"lookback_hours": 48, "max_articles_per_source": 20, "http_timeout": 10}
    collector = GovCollector(config)
    articles = collector.collect(source)

    assert len(articles) >= 1
    assert all(a["priority_flag"] is True for a in articles)
    assert all(a["source_type"] == "gov" for a in articles)


def test_gov_collector_failed_source_returns_empty(monkeypatch):
    """GovCollector returns [] and populates errors when httpx raises."""
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: (_ for _ in ()).throw(
        httpx.ConnectError("Connection refused")
    ))

    from intel.collect.gov import GovCollector

    source = MagicMock()
    source.id = 1
    source.name = "Bad Gov Site"
    source.url = "https://nonexistent.gov/press"

    collector = GovCollector({"lookback_hours": 48, "max_articles_per_source": 20, "http_timeout": 5})
    articles = collector.collect(source)

    assert articles == []
    assert len(collector.errors) == 1
    assert collector.errors[0]["source"] == "Bad Gov Site"


# ── GDELTCollector tests ──────────────────────────────────────────────────────

def test_gdelt_collector_returns_articles(monkeypatch):
    """GDELTCollector maps API response to article dicts."""
    gdelt_response = json.dumps({
        "articles": [
            {
                "title": "China Taiwan military drills intensify",
                "url": "https://reuters.com/china-taiwan",
                "domain": "reuters.com",
                "seendate": "20260101T120000Z",
            },
            {
                "title": "TSMC supply chain under scrutiny",
                "url": "https://bloomberg.com/tsmc",
                "domain": "bloomberg.com",
                "seendate": "20260101T080000Z",
            },
        ]
    })
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: MockResponse(gdelt_response, 200, url))

    from intel.collect.gdelt import GDELTCollector

    wl = MagicMock()
    wl.name = "Taiwan strait"
    wl.keywords = json.dumps(["Taiwan", "TSMC", "PLA"])

    collector = GDELTCollector({"lookback_hours": 48, "max_articles_per_source": 20, "http_timeout": 10})
    articles = collector.collect(wl)

    assert len(articles) == 2
    assert articles[0]["title"] == "China Taiwan military drills intensify"
    assert articles[0]["source_type"] == "api"
    assert articles[0]["priority_flag"] is False


def test_gdelt_empty_keywords_returns_empty(monkeypatch):
    """GDELTCollector skips API call when watch list has no keywords."""
    called = []
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: called.append(url) or MockResponse("{}", 200))

    from intel.collect.gdelt import GDELTCollector

    wl = MagicMock()
    wl.name = "Empty list"
    wl.keywords = json.dumps([])

    collector = GDELTCollector({"lookback_hours": 48, "max_articles_per_source": 20, "http_timeout": 10})
    articles = collector.collect(wl)

    assert articles == []
    assert not called


# ── NitterCollector tests ─────────────────────────────────────────────────────

def test_nitter_falls_back_to_second_instance(monkeypatch):
    """NitterCollector skips a down instance and uses the next working one."""
    instances = ["https://nitter-down.example.com", "https://nitter-ok.example.com"]
    config = {
        "nitter_instances": instances,
        "lookback_hours": 48,
        "max_articles_per_source": 20,
        "http_timeout": 5,
    }

    def mock_get(url, **kwargs):
        if "nitter-down" in url:
            raise httpx.ConnectError("Connection refused")
        return MockResponse("", 200, url)

    monkeypatch.setattr(httpx, "get", mock_get)
    monkeypatch.setattr(feedparser_module, "parse", lambda url: _make_feed(
        ("Tweet about Taiwan strait tensions", "PLA exercises intensify near the strait.")
    ))

    from intel.collect.twitter_nitter import NitterCollector

    account = MagicMock()
    account.id = 1
    account.handle = "TestAccount"
    account.priority = 2

    collector = NitterCollector(config)
    instance = collector._find_instance()
    assert instance == "https://nitter-ok.example.com"


def test_nitter_no_instances_returns_empty(monkeypatch):
    """NitterCollector returns [] (not a crash) when all instances are down."""
    monkeypatch.setattr(
        httpx, "get",
        lambda url, **kwargs: (_ for _ in ()).throw(httpx.ConnectError("down"))
    )

    from intel.collect.twitter_nitter import NitterCollector

    account = MagicMock()
    account.id = 1
    account.handle = "SomeAccount"
    account.priority = 2

    config = {
        "nitter_instances": ["https://nitter1.example.com", "https://nitter2.example.com"],
        "lookback_hours": 48,
        "max_articles_per_source": 20,
        "http_timeout": 5,
    }
    collector = NitterCollector(config)
    articles = collector.collect(account)

    assert articles == []
    assert len(collector.errors) == 1


def test_nitter_collects_tweets_from_working_instance(monkeypatch):
    """NitterCollector returns article dicts from a working Nitter RSS feed."""
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: MockResponse("", 200, url))
    monkeypatch.setattr(feedparser_module, "parse", lambda url: _make_feed(
        ("Taiwan strait update from analyst", "Carrier group movements suggest increased readiness."),
        ("PLA exercise details emerge", "Satellite imagery confirms expanded exercise zone."),
    ))

    from intel.collect.twitter_nitter import NitterCollector

    account = MagicMock()
    account.id = 7
    account.handle = "geopolitics_analyst"
    account.priority = 1

    config = {
        "nitter_instances": ["https://nitter.example.com"],
        "lookback_hours": 48,
        "max_articles_per_source": 20,
        "http_timeout": 5,
    }
    collector = NitterCollector(config)
    articles = collector.collect(account)

    assert len(articles) == 2
    assert articles[0]["source_type"] == "social"
    assert articles[0]["priority_flag"] is True  # priority == 1
    assert articles[0]["account_id"] == 7
    assert articles[0]["url"] is not None


# ── TelegramCollector tests ───────────────────────────────────────────────────

def test_telegram_no_credentials_returns_empty():
    """TelegramCollector returns [] without making any API calls when credentials absent."""
    from intel.collect.telegram import TelegramCollector

    account = MagicMock()
    account.id = 1
    account.handle = "@some_channel"
    account.priority = 2

    config = {"telegram_api_id": "", "telegram_api_hash": "", "lookback_hours": 48, "max_articles_per_source": 20}
    collector = TelegramCollector(config)
    articles = collector.collect(account)

    assert articles == []
    assert collector.errors == []


# ── DocCollector tests ────────────────────────────────────────────────────────

def test_doc_collector_missing_file_returns_empty():
    """DocCollector returns [] when the source path does not exist."""
    from intel.collect.docs import DocCollector

    source = MagicMock()
    source.id = 1
    source.name = "Missing PDF"
    source.url = "/nonexistent/path/report.pdf"

    collector = DocCollector({"max_articles_per_source": 20})
    articles = collector.collect(source)

    assert articles == []
    assert len(collector.errors) == 1
    assert "not found" in collector.errors[0]["error"].lower()


# ── Integration: parallel collection in run --full ────────────────────────────

def test_run_full_uses_parallel_collectors(isolated_env, monkeypatch):
    """run --full calls all relevant collectors, not just RSS."""
    from intel.collect import rss, gov, gdelt, twitter_nitter, telegram, docs

    called = []

    def make_mock_run_all(name, count=0):
        def mock_run_all(self, args):
            called.append(name)
            return count
        return mock_run_all

    monkeypatch.setattr(rss.RSSCollector, "run_all", make_mock_run_all("rss", 2))
    monkeypatch.setattr(gdelt.GDELTCollector, "run_all", make_mock_run_all("gdelt", 1))

    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code == 0, result.output
    # RSS always runs (source exists in fixture); GDELT always runs (watch list exists)
    assert "rss" in called
    assert "gdelt" in called


def test_run_full_with_gov_source_sets_priority_flag(isolated_env, monkeypatch):
    """Articles collected from a gov source are stored with priority_flag=True."""
    from intel.db import Source, Article

    Source.create(
        name="White House",
        url="https://whitehouse.gov/briefings",
        type="gov",
        created_at=datetime.utcnow(),
    )

    listing_html = (
        '<html><body>'
        '<a href="https://whitehouse.gov/press/statement-on-allied-cooperation">'
        'White House Issues Statement on Allied Cooperation and Pacific Security</a>'
        '</body></html>'
    )
    press_html = (
        '<html><body><main>'
        '<p>The administration reaffirmed commitment to allied security in the Indo-Pacific '
        'region, citing ongoing concerns about military posturing near Taiwan.</p>'
        '</main></body></html>'
    )

    call_count = [0]

    def mock_get(url, **kwargs):
        call_count[0] += 1
        if "whitehouse.gov/briefings" in url and call_count[0] == 1:
            return MockResponse(listing_html, 200, url)
        return MockResponse(press_html, 200, url)

    monkeypatch.setattr(httpx, "get", mock_get)

    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code == 0, result.output

    gov_articles = list(Article.select().where(Article.source_type == "gov"))
    assert len(gov_articles) >= 1
    assert all(a.priority_flag for a in gov_articles)
