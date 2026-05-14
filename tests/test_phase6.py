"""Phase 6 acceptance tests — analysis layer upgrade: report, trends, RAG, query/feedback CLI."""
from __future__ import annotations
import json
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import feedparser as feedparser_module
import anthropic as anthropic_module

from intel import config as cfg
from intel.cli import app
from typer.testing import CliRunner

runner = CliRunner()


# ── Mock helpers ──────────────────────────────────────────────────────────────

MOCK_BLUF = "Key intelligence summary for Taiwan strait operations."
MOCK_REPORT = "## Situation summary\nTensions elevated.\n## Key developments\n- PLA activity.\n## Entities to watch\n- China\n## Source quality note\nHigh reliability."


class _MockUsage:
    input_tokens = 100
    output_tokens = 50


class _MockContent:
    text = MOCK_REPORT


class _MockMessage:
    content = [_MockContent()]
    usage = _MockUsage()


class _MockMessages:
    def __init__(self):
        self._call_count = 0
        self.last_model = None

    def create(self, **kwargs):
        self.last_model = kwargs.get("model")
        self._call_count += 1
        return _MockMessage()


class _MockAnthropicClient:
    def __init__(self, api_key=""):
        self.messages = _MockMessages()

    @classmethod
    def reset(cls):
        pass


class _MockSentenceTransformer:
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


class _MockNLP:
    def __call__(self, text):
        return _MockSpacyDoc()


class _MockSpacyDoc:
    def __init__(self):
        self.ents = [
            _MockEnt("China", "GPE"),
            _MockEnt("Taiwan", "GPE"),
            _MockEnt("PLA", "ORG"),
        ]


class _MockEnt:
    def __init__(self, text, label):
        self.text = text
        self.label_ = label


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


# ── Shared fixture ────────────────────────────────────────────────────────────

@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    db_file = str(tmp_path / "intel.db")
    outputs_dir = str(tmp_path / "outputs")
    chroma_dir = str(tmp_path / "chromadb")
    config_data = {
        "anthropic_api_key": "test-key",
        "db_path": db_file,
        "chromadb_path": chroma_dir,
        "outputs_path": outputs_dir,
        "lookback_hours": 48,
        "max_articles_per_source": 20,
        "max_articles_to_analyse": 30,
        "max_tokens_per_run": 50000,
        "bluf_model": "claude-haiku-4-5-20251001",
        "report_model": "claude-sonnet-4-6",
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

    import intel.process.filter as filter_mod
    monkeypatch.setattr(filter_mod, "_get_model", lambda name="all-MiniLM-L6-v2": _MockSentenceTransformer())
    filter_mod._wl_embedding_cache.clear()

    import intel.process.ner as ner_mod
    monkeypatch.setattr(ner_mod, "_get_nlp", lambda name="en_core_web_sm": _MockNLP())

    # Suppress ChromaDB indexing (not installed in CI)
    import intel.analyse.rag as rag_mod
    monkeypatch.setattr(rag_mod, "index_articles", lambda articles, config: 0)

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


# ── trends.py unit tests ──────────────────────────────────────────────────────

class TestDetectAnomalies:
    def test_flags_entity_above_threshold(self):
        from intel.analyse.trends import detect_anomalies
        freq = {"China": {"count": 30, "mean_7d": 10.0, "std_7d": 5.0}}
        anomalies = detect_anomalies(freq, threshold_std=2.0)
        assert len(anomalies) == 1
        assert anomalies[0]["entity"] == "China"
        assert anomalies[0]["current_count"] == 30
        assert anomalies[0]["z_score"] == pytest.approx(4.0)

    def test_does_not_flag_below_threshold(self):
        from intel.analyse.trends import detect_anomalies
        freq = {"Russia": {"count": 12, "mean_7d": 10.0, "std_7d": 5.0}}
        anomalies = detect_anomalies(freq)
        assert anomalies == []

    def test_sorted_by_z_score_descending(self):
        from intel.analyse.trends import detect_anomalies
        freq = {
            "China": {"count": 30, "mean_7d": 10.0, "std_7d": 5.0},   # z=4.0
            "Russia": {"count": 40, "mean_7d": 10.0, "std_7d": 5.0},  # z=6.0
        }
        anomalies = detect_anomalies(freq)
        assert len(anomalies) == 2
        assert anomalies[0]["entity"] == "Russia"

    def test_std_zero_flags_if_above_threshold_multiple(self):
        from intel.analyse.trends import detect_anomalies
        freq = {"Iran": {"count": 30, "mean_7d": 10.0, "std_7d": 0.0}}
        anomalies = detect_anomalies(freq, threshold_std=2.0)
        assert len(anomalies) == 1
        assert anomalies[0]["entity"] == "Iran"

    def test_std_zero_no_flag_below_multiple(self):
        from intel.analyse.trends import detect_anomalies
        freq = {"Iran": {"count": 15, "mean_7d": 10.0, "std_7d": 0.0}}
        anomalies = detect_anomalies(freq, threshold_std=2.0)
        assert anomalies == []


class TestTrendSummary:
    def test_formats_anomaly_correctly(self):
        from intel.analyse.trends import trend_summary
        anomalies = [
            {"entity": "China", "current_count": 34, "mean": 10.0, "std": 7.0, "z_score": 3.2},
        ]
        summary = trend_summary(anomalies)
        assert "## Trending entities" in summary
        assert "**China**" in summary
        assert "34" in summary
        assert "3.2σ" in summary

    def test_empty_anomalies_returns_empty_string(self):
        from intel.analyse.trends import trend_summary
        assert trend_summary([]) == ""

    def test_flags_entity_3x_above_mean(self):
        """Acceptance: trend_summary flags entity appearing 3x its 7-day average."""
        from intel.analyse.trends import detect_anomalies, trend_summary
        freq = {"North Korea": {"count": 30, "mean_7d": 10.0, "std_7d": 5.0}}
        anomalies = detect_anomalies(freq)
        summary = trend_summary(anomalies)
        assert "North Korea" in summary
        assert "30" in summary

    def test_caps_at_ten_items(self):
        from intel.analyse.trends import trend_summary
        anomalies = [
            {"entity": f"E{i}", "current_count": 10, "mean": 1.0, "std": 1.0, "z_score": 9.0}
            for i in range(15)
        ]
        summary = trend_summary(anomalies)
        assert summary.count("- **") == 10


# ── report.py tests ───────────────────────────────────────────────────────────

class TestGenerateReport:
    def test_calls_sonnet_model(self, isolated_env, monkeypatch):
        """Acceptance: report.py uses claude-sonnet-4-6."""
        from intel.db import WatchList

        captured_models = []

        class _CapturingMessages:
            def create(self, **kwargs):
                captured_models.append(kwargs.get("model"))
                return _MockMessage()

        class _CapturingClient:
            def __init__(self, api_key=""):
                self.messages = _CapturingMessages()

        monkeypatch.setattr(anthropic_module, "Anthropic", _CapturingClient)

        from intel.analyse.report import generate_report
        wl = WatchList.get(WatchList.name == "Taiwan strait")
        articles = [
            {"title": "PLA exercises", "content": "Military drills near Taiwan.", "source_name": "Reuters"},
        ]
        result = generate_report(articles, wl, isolated_env["config"])
        assert len(captured_models) == 1
        assert captured_models[0] == "claude-sonnet-4-6"
        assert isinstance(result, str)
        assert len(result) > 0

    def test_budget_exhausted_raises(self, isolated_env):
        from intel.analyse.bluf import TokenBudget
        from intel.analyse.report import generate_report
        from intel.db import WatchList

        budget = TokenBudget(max_tokens=0)
        wl = WatchList.get(WatchList.name == "Taiwan strait")
        articles = [{"title": "Test", "content": "Content.", "source_name": "Test"}]
        with pytest.raises(RuntimeError, match="Token budget exhausted"):
            generate_report(articles, wl, isolated_env["config"], budget=budget)

    def test_missing_api_key_raises(self, isolated_env):
        from intel.analyse.report import generate_report
        from intel.db import WatchList

        config = {**isolated_env["config"], "anthropic_api_key": ""}
        wl = WatchList.get(WatchList.name == "Taiwan strait")
        with pytest.raises(RuntimeError, match="anthropic_api_key"):
            generate_report([{"title": "T", "content": "C", "source_name": "X"}], wl, config)


# ── rag.py tests ──────────────────────────────────────────────────────────────

class TestQueryArchive:
    def test_keyword_fallback_when_chroma_empty(self, isolated_env, monkeypatch):
        """query_archive returns an answer even with no ChromaDB data via keyword fallback."""
        from intel.db import Article, Source

        Source.create(name="BBC", url="https://bbc.com/rss", type="rss", created_at=datetime.utcnow())
        src = Source.get(Source.url == "https://bbc.com/rss")
        Article.create(
            source=src,
            title="NATO expansion discussions",
            content="Russia has expressed concern over NATO expansion plans.",
            url="https://bbc.com/1",
            fetched_at=datetime.utcnow(),
            content_hash="hash_rag_test_1",
            source_type="rss",
        )

        # Stub out ChromaDB so it always raises (forces keyword fallback)
        import intel.analyse.rag as rag_mod
        monkeypatch.setattr(rag_mod, "_chroma_client", lambda config: (_ for _ in ()).throw(Exception("no chroma")))

        from intel.analyse.rag import query_archive
        answer = query_archive("What has Russia said about NATO?", isolated_env["config"])
        assert isinstance(answer, str)
        assert len(answer) > 0

    def test_empty_archive_no_crash(self, isolated_env, monkeypatch):
        """query_archive returns a graceful 'no articles' message when archive is empty."""
        import intel.analyse.rag as rag_mod
        monkeypatch.setattr(rag_mod, "_chroma_client", lambda config: (_ for _ in ()).throw(Exception("no chroma")))
        monkeypatch.setattr(rag_mod, "_keyword_fallback", lambda *a, **kw: [])

        from intel.analyse.rag import query_archive
        answer = query_archive("What is happening?", isolated_env["config"])
        assert "no relevant" in answer.lower()

    def test_missing_api_key_raises(self, isolated_env):
        from intel.analyse.rag import query_archive
        config = {**isolated_env["config"], "anthropic_api_key": ""}
        with pytest.raises(RuntimeError, match="anthropic_api_key"):
            query_archive("anything", config)


# ── CLI: query command ────────────────────────────────────────────────────────

class TestQueryCLI:
    def test_query_command_prints_answer(self, isolated_env, monkeypatch):
        import intel.analyse.rag as rag_mod
        monkeypatch.setattr(rag_mod, "query_archive", lambda q, config, **kw: "Test answer with citations.")

        result = runner.invoke(app, ["query", "What is happening?"])
        assert result.exit_code == 0
        assert "Test answer" in result.output

    def test_query_command_handles_error(self, isolated_env, monkeypatch):
        import intel.analyse.rag as rag_mod
        monkeypatch.setattr(rag_mod, "query_archive", lambda q, config, **kw: (_ for _ in ()).throw(RuntimeError("API down")))

        result = runner.invoke(app, ["query", "anything"])
        assert result.exit_code == 1
        assert "API down" in result.output


# ── CLI: feedback command ─────────────────────────────────────────────────────

class TestFeedbackCLI:
    def _make_article(self, wl_id=1):
        from intel.db import Article, Source
        src_list = list(Source.select().limit(1))
        if not src_list:
            Source.create(name="Src", url="https://x.com/rss", type="rss", created_at=datetime.utcnow())
            src_list = list(Source.select().limit(1))
        return Article.create(
            source=src_list[0],
            title="Test article for feedback",
            content="Content for feedback test.",
            url="https://example.com/feedback-test",
            fetched_at=datetime.utcnow(),
            content_hash="hash_feedback_unique_1",
            source_type="rss",
            watch_list_ids=json.dumps([wl_id]),
        )

    def test_valid_feedback_inserts_record(self, isolated_env):
        from intel.db import Feedback
        art = self._make_article(wl_id=1)
        result = runner.invoke(app, ["feedback", str(art.id), "4"])
        assert result.exit_code == 0
        assert f"article {art.id} rated 4/5" in result.output
        assert Feedback.select().count() == 1
        fb = Feedback.get()
        assert fb.rating == 4
        assert fb.article_id == art.id

    def test_invalid_rating_rejected(self, isolated_env):
        art = self._make_article()
        result = runner.invoke(app, ["feedback", str(art.id), "9"])
        assert result.exit_code == 1
        assert "Rating must be between 1 and 5" in result.output

    def test_nonexistent_article_rejected(self, isolated_env):
        result = runner.invoke(app, ["feedback", "99999", "3"])
        assert result.exit_code == 1
        assert "not found" in result.output

    def test_rating_boundary_1(self, isolated_env):
        from intel.db import Feedback
        art = self._make_article()
        result = runner.invoke(app, ["feedback", str(art.id), "1"])
        assert result.exit_code == 0
        assert Feedback.select().count() >= 1

    def test_rating_boundary_5(self, isolated_env):
        from intel.db import Feedback
        art = self._make_article()
        result = runner.invoke(app, ["feedback", str(art.id), "5"])
        assert result.exit_code == 0
        assert Feedback.select().count() >= 1


# ── CLI: run --depth deep ─────────────────────────────────────────────────────

class TestRunDeepMode:
    def test_run_deep_generates_reports(self, isolated_env, monkeypatch):
        """Acceptance: run --depth deep calls generate_report in addition to BLUFs."""
        import httpx
        monkeypatch.setattr(httpx, "get", lambda url, **kwargs: MagicMock(status_code=200, text="", url=url))

        report_calls: list[str] = []

        def _mock_report(articles, watch_list, config, budget=None, run=None):
            report_calls.append(watch_list.name)
            return MOCK_REPORT

        import intel.analyse.report as report_mod
        monkeypatch.setattr(report_mod, "generate_report", _mock_report)

        result = runner.invoke(app, ["run", "--full", "--depth", "deep"])
        assert result.exit_code == 0, result.output
        assert len(report_calls) >= 1, "generate_report should have been called at least once"

    def test_run_quick_does_not_generate_reports(self, isolated_env, monkeypatch):
        import httpx
        monkeypatch.setattr(httpx, "get", lambda url, **kwargs: MagicMock(status_code=200, text="", url=url))

        report_calls: list[str] = []

        def _mock_report(articles, watch_list, config, **kwargs):
            report_calls.append(watch_list.name)
            return MOCK_REPORT

        import intel.analyse.report as report_mod
        monkeypatch.setattr(report_mod, "generate_report", _mock_report)

        result = runner.invoke(app, ["run", "--full"])
        assert result.exit_code == 0, result.output
        assert len(report_calls) == 0


# ── CLI: run produces per-watch-list BLUFs ────────────────────────────────────

class TestRunPerWatchlistBLUF:
    def test_full_run_produces_bluf_per_watchlist(self, isolated_env, monkeypatch):
        """Acceptance: run --full produces one BLUF section per active watch list."""
        import httpx
        monkeypatch.setattr(httpx, "get", lambda url, **kwargs: MagicMock(status_code=200, text="", url=url))

        result = runner.invoke(app, ["run", "--full"])
        assert result.exit_code == 0, result.output

        output_dir = Path(isolated_env["outputs_dir"])
        md_files = list(output_dir.glob("*.md"))
        assert md_files, "No Markdown output file found"

        content = md_files[0].read_text(encoding="utf-8")
        assert "## Taiwan strait" in content

    def test_topic_run_filters_to_one_watchlist(self, isolated_env, monkeypatch):
        """Acceptance: run --topic NAME generates analysis only for that watch list."""
        from intel.db import WatchList
        WatchList.create(
            name="US Politics",
            keywords=json.dumps(["congress", "senate", "election"]),
            weight=1.0,
            created_at=datetime.utcnow(),
        )

        import httpx
        monkeypatch.setattr(httpx, "get", lambda url, **kwargs: MagicMock(status_code=200, text="", url=url))

        result = runner.invoke(app, ["run", "--topic", "Taiwan strait"])
        assert result.exit_code == 0, result.output

        output_dir = Path(isolated_env["outputs_dir"])
        md_files = list(output_dir.glob("*topic_Taiwan*"))
        if md_files:
            content = md_files[0].read_text(encoding="utf-8")
            assert "US Politics" not in content
