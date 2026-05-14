"""Phase 5 acceptance tests — processing layer upgrade: semantic filter, NER, ranker, scraper."""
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


MOCK_BLUF = "Tensions in the Taiwan Strait have escalated significantly."


class _MockUsage:
    input_tokens = 80
    output_tokens = 40


class _MockContent:
    text = MOCK_BLUF


class _MockMessage:
    content = [_MockContent()]
    usage = _MockUsage()


class _MockMessages:
    def create(self, **kwargs):
        return _MockMessage()


class _MockAnthropicClient:
    def __init__(self, api_key=""):
        self.messages = _MockMessages()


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
    ("China Taiwan military tensions", "PLA conducted exercises near the Taiwan strait."),
)


# ── Mock embedding model ──────────────────────────────────────────────────────

class _MockSentenceTransformer:
    """Returns unit-normalized embeddings seeded by the first 8 chars of each text."""

    def encode(self, texts, **kwargs):
        import numpy as np
        result = []
        for text in texts:
            vec = np.zeros(8, dtype=np.float32)
            for i, ch in enumerate(text[:8]):
                vec[i % 8] += ord(ch) / 128.0
            nrm = float(np.linalg.norm(vec)) + 1e-10
            result.append((vec / nrm).astype(np.float32))
        return result


class _MockSpacyDoc:
    def __init__(self):
        self.ents = [
            _MockEnt("China", "GPE"),
            _MockEnt("Taiwan", "GPE"),
            _MockEnt("PLA", "ORG"),
            _MockEnt("Xi Jinping", "PERSON"),
        ]


class _MockEnt:
    def __init__(self, text, label):
        self.text = text
        self.label_ = label


class _MockNLP:
    def __call__(self, text):
        return _MockSpacyDoc()


# ── Shared fixture ────────────────────────────────────────────────────────────

@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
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
        "keyword_boost": 0.15,
        "embedding_model": "all-MiniLM-L6-v2",
        "http_timeout": 10,
        "nitter_instances": ["https://nitter.example.com"],
    }
    monkeypatch.setattr(cfg, "_config_cache", config_data)
    monkeypatch.setattr(cfg, "load_config", lambda: config_data)
    monkeypatch.setattr(feedparser_module, "parse", lambda url: MOCK_FEED)
    monkeypatch.setattr(anthropic_module, "Anthropic", _MockAnthropicClient)
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: MockResponse("", 200, url))

    import intel.process.filter as filter_mod
    monkeypatch.setattr(filter_mod, "_get_model", lambda name="all-MiniLM-L6-v2": _MockSentenceTransformer())
    filter_mod._wl_embedding_cache.clear()

    import intel.process.ner as ner_mod
    monkeypatch.setattr(ner_mod, "_get_nlp", lambda name="en_core_web_sm": _MockNLP())

    from intel.db import init_db, Source, WatchList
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
        entity_names=json.dumps(["Taiwan", "PLA"]),
        weight=1.5,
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


# ── filter.py: semantic scoring ───────────────────────────────────────────────

def test_semantic_score_identical_vectors():
    """Identical embeddings yield cosine similarity of 1.0."""
    from intel.process.filter import semantic_score
    vec = [0.5, 0.5, 0.5, 0.5]
    assert abs(semantic_score(vec, [vec]) - 1.0) < 1e-4


def test_semantic_score_orthogonal_vectors():
    """Orthogonal embeddings yield similarity of 0.0."""
    from intel.process.filter import semantic_score
    a = [1.0, 0.0, 0.0, 0.0]
    b = [0.0, 1.0, 0.0, 0.0]
    assert abs(semantic_score(a, [b])) < 1e-4


def test_semantic_score_empty_watch_lists():
    from intel.process.filter import semantic_score
    assert semantic_score([1.0, 0.0], []) == 0.0


def test_filter_articles_semantic_scoring(isolated_env):
    """filter_articles uses semantic scoring and attaches relevance_score."""
    from intel.process.filter import filter_articles

    articles = [
        {"id": 1, "title": "China Taiwan military drills", "content": "PLA exercises near strait."},
        {"id": 2, "title": "Global weather patterns", "content": "Rain forecast for Europe."},
    ]
    result = filter_articles(articles, threshold=0.01)
    assert any(a.get("relevance_score", 0) > 0 for a in result)
    for a in result:
        assert "relevance_score" in a
        assert "watch_list_ids" in a


def test_filter_falls_back_to_keyword_when_model_unavailable(isolated_env, monkeypatch):
    """filter_articles falls back to keyword scoring when embedding model raises."""
    import intel.process.filter as filter_mod
    monkeypatch.setattr(filter_mod, "_get_model", lambda name="all-MiniLM-L6-v2": (_ for _ in ()).throw(
        RuntimeError("model unavailable")
    ))
    filter_mod._wl_embedding_cache.clear()

    from intel.process.filter import filter_articles
    articles = [
        {"id": 1, "title": "China Taiwan crisis", "content": "PLA strait Taiwan drills."},
        {"id": 2, "title": "Sports news today", "content": "Football match results."},
    ]
    result = filter_articles(articles, threshold=0.05)
    # Keyword fallback: article 1 has keyword matches, article 2 does not
    titles = [a["title"] for a in result]
    assert "China Taiwan crisis" in titles


def test_watch_list_embeddings_are_cached(isolated_env):
    """Second filter_articles call reuses cached watch list embeddings."""
    import intel.process.filter as filter_mod
    filter_mod._wl_embedding_cache.clear()

    encode_calls = [0]
    original_model = _MockSentenceTransformer()

    class CountingModel:
        def encode(self, texts, **kwargs):
            encode_calls[0] += len(texts)
            return original_model.encode(texts, **kwargs)

    import intel.process.filter as fm
    original_get_model = fm._get_model
    fm._get_model = lambda name="all-MiniLM-L6-v2": CountingModel()

    articles = [{"id": 1, "title": "Taiwan military exercises", "content": "PLA drills near Taiwan."}]

    from intel.process.filter import filter_articles
    filter_articles(articles, threshold=0.01)
    calls_after_first = encode_calls[0]

    # Second call — watch list embeddings should be in cache
    filter_articles(articles, threshold=0.01)
    calls_after_second = encode_calls[0]

    fm._get_model = original_get_model

    # Watch list texts should NOT be re-encoded on second call
    assert calls_after_second > calls_after_first  # article was re-encoded
    wl_calls_second = calls_after_second - calls_after_first
    assert wl_calls_second <= len(articles)  # only article, not watch list


# ── ner.py ────────────────────────────────────────────────────────────────────

def test_extract_entities_identifies_gpe(isolated_env):
    """extract_entities returns GPE entities for country/region names."""
    from intel.process.ner import extract_entities
    result = extract_entities("China and Taiwan are at the centre of the dispute.")
    assert "China" in result["gpes"]
    assert "Taiwan" in result["gpes"]


def test_extract_entities_identifies_orgs(isolated_env):
    """extract_entities returns ORG entities."""
    from intel.process.ner import extract_entities
    result = extract_entities("The PLA conducted exercises near Taiwan's coastline.")
    assert "PLA" in result["orgs"]


def test_extract_entities_identifies_persons(isolated_env):
    """extract_entities returns PERSON entities."""
    from intel.process.ner import extract_entities
    result = extract_entities("Xi Jinping addressed the nation on Taiwan policy.")
    assert "Xi Jinping" in result["persons"]


def test_run_ner_skips_already_populated(isolated_env):
    """run_ner_on_articles does not overwrite articles that already have entities."""
    from intel.db import init_db, Article
    from intel.process.ner import run_ner_on_articles
    import intel.process.ner as ner_mod

    init_db(isolated_env["db_file"])
    existing_entities = json.dumps({"persons": ["Pre-existing"], "orgs": [], "gpes": [], "events": []})
    art = Article.create(
        title="Test article",
        content="Some content",
        fetched_at=datetime.utcnow(),
        content_hash="abc123",
        source_type="rss",
        entities=existing_entities,
    )

    call_count = [0]
    original_nlp = ner_mod._get_nlp

    def counting_nlp(name="en_core_web_sm"):
        call_count[0] += 1
        return original_nlp(name)

    ner_mod._get_nlp = counting_nlp
    run_ner_on_articles([art])
    ner_mod._get_nlp = original_nlp

    assert call_count[0] == 0  # NLP never called — article already had entities
    refreshed = Article.get_by_id(art.id)
    assert "Pre-existing" in refreshed.entities


# ── ranker.py ────────────────────────────────────────────────────────────────

def test_rank_articles_applies_watch_list_weight():
    """Articles matched to higher-weight watch lists rank above lower-weight ones."""
    from intel.process.ranker import rank_articles

    wl_low = MagicMock(); wl_low.id = 1; wl_low.weight = 0.5
    wl_high = MagicMock(); wl_high.id = 2; wl_high.weight = 2.0

    articles = [
        {"id": 1, "title": "Low priority", "relevance_score": 0.5,
         "watch_list_ids": json.dumps([1]), "priority_flag": False},
        {"id": 2, "title": "High priority", "relevance_score": 0.5,
         "watch_list_ids": json.dumps([2]), "priority_flag": False},
    ]
    ranked = rank_articles(articles, [wl_low, wl_high], [])
    assert ranked[0]["title"] == "High priority"


def test_rank_articles_priority_flag_boost():
    """priority_flag=True articles receive a +0.2 boost to final_score."""
    from intel.process.ranker import rank_articles

    wl = MagicMock(); wl.id = 1; wl.weight = 1.0

    articles = [
        {"id": 1, "title": "Normal source", "relevance_score": 0.6,
         "watch_list_ids": json.dumps([1]), "priority_flag": False},
        {"id": 2, "title": "Priority source", "relevance_score": 0.5,
         "watch_list_ids": json.dumps([1]), "priority_flag": True},
    ]
    ranked = rank_articles(articles, [wl], [])
    # Priority source (0.5 + 0.2 = 0.7) should beat normal source (0.6)
    assert ranked[0]["title"] == "Priority source"
    assert ranked[0]["final_score"] == pytest.approx(0.7, abs=0.001)


def test_rank_articles_feedback_boost():
    """Watch lists with positive feedback history boost matched articles."""
    from intel.process.ranker import rank_articles

    wl_liked = MagicMock(); wl_liked.id = 1; wl_liked.weight = 1.0
    wl_neutral = MagicMock(); wl_neutral.id = 2; wl_neutral.weight = 1.0

    fb1 = MagicMock(); fb1.watch_list_id = 1; fb1.rating = 5
    fb2 = MagicMock(); fb2.watch_list_id = 1; fb2.rating = 5
    fb3 = MagicMock(); fb3.watch_list_id = 1; fb3.rating = 4

    articles = [
        {"id": 1, "title": "Liked topic", "relevance_score": 0.5,
         "watch_list_ids": json.dumps([1]), "priority_flag": False},
        {"id": 2, "title": "Neutral topic", "relevance_score": 0.5,
         "watch_list_ids": json.dumps([2]), "priority_flag": False},
    ]
    ranked = rank_articles(articles, [wl_liked, wl_neutral], [fb1, fb2, fb3])
    assert ranked[0]["title"] == "Liked topic"


# ── ScraperCollector ──────────────────────────────────────────────────────────

def test_scraper_collector_extracts_articles(monkeypatch):
    """ScraperCollector returns article dicts from a scraped site."""
    listing_html = (
        '<html><body>'
        '<h2><a href="https://osint.example.com/analysis/north-korea-missile-launch">'
        'North Korea Conducts Ballistic Missile Launch in Disputed Waters</a></h2>'
        '<h2><a href="https://osint.example.com/analysis/iran-nuclear-deal-update">'
        'Iran Nuclear Deal Negotiations Reach Critical Turning Point</a></h2>'
        '</body></html>'
    )
    # Use a dynamic recent date so the article stays within the 48h lookback window
    _recent = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    article_html = (
        '<html>'
        f'<head><meta property="article:published_time" content="{_recent}"/>'
        '<title>North Korea Missile Analysis</title></head>'
        '<body><article><p>Detailed analysis of the North Korean missile launch and '
        'its implications for regional security across the Korean peninsula.</p></article>'
        '</body></html>'
    )

    call_count = [0]

    def mock_get(url, **kwargs):
        call_count[0] += 1
        if call_count[0] == 1:
            return MockResponse(listing_html, 200, url)
        return MockResponse(article_html, 200, url)

    monkeypatch.setattr(httpx, "get", mock_get)

    from intel.collect.scraper import ScraperCollector

    source = MagicMock()
    source.id = 10
    source.name = "OSINT Example"
    source.url = "https://osint.example.com/analysis"
    source.notes = None

    config = {"lookback_hours": 48, "max_articles_per_source": 20, "http_timeout": 10}
    collector = ScraperCollector(config)
    articles = collector.collect(source)

    assert len(articles) >= 1
    assert all(a["source_type"] == "scrape" for a in articles)
    assert all(a["priority_flag"] is False for a in articles)
    assert all(a["source_id"] == 10 for a in articles)


def test_scraper_collector_failed_index_returns_empty(monkeypatch):
    """ScraperCollector returns [] and logs error when index page fetch fails."""
    monkeypatch.setattr(
        httpx, "get",
        lambda url, **kwargs: (_ for _ in ()).throw(httpx.ConnectError("refused"))
    )

    from intel.collect.scraper import ScraperCollector

    source = MagicMock()
    source.id = 1
    source.name = "Unreachable Site"
    source.url = "https://unreachable.example.com/news"
    source.notes = None

    collector = ScraperCollector({"lookback_hours": 48, "max_articles_per_source": 20, "http_timeout": 5})
    articles = collector.collect(source)

    assert articles == []
    assert len(collector.errors) == 1
    assert collector.errors[0]["source"] == "Unreachable Site"


# ── Integration: pipeline with Phase 5 modules ───────────────────────────────

def test_run_full_includes_scraper_collector(isolated_env, monkeypatch):
    """ScraperCollector is called when a 'scrape' source is active."""
    from intel.db import Source
    from intel.collect import scraper

    Source.create(
        name="Bellingcat",
        url="https://bellingcat.com/news",
        type="scrape",
        created_at=datetime.utcnow(),
    )

    called = []

    def mock_scraper_run_all(self, args):
        called.append("scraper")
        return 0

    monkeypatch.setattr(scraper.ScraperCollector, "run_all", mock_scraper_run_all)

    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code == 0, result.output
    assert "scraper" in called


def test_run_full_pipeline_completes_with_phase5_modules(isolated_env):
    """run --full succeeds end-to-end with NER and ranker wired in."""
    result = runner.invoke(app, ["run", "--full"])
    assert result.exit_code == 0, result.output
    outputs = Path(isolated_env["outputs_dir"])
    md_files = list(outputs.glob("*.md"))
    assert md_files, "Expected .md output file"
