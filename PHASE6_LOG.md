# Phase 6 Log — Analysis Layer Upgrade

**Date completed:** 2026-05-14
**Tests:** 26 new (test_phase6.py) + 1 Phase 5 fix → 88 total passing

---

## What was built

### `intel/analyse/report.py`
Deep structured situation report generator. Uses `claude-sonnet-4-6` (vs Haiku for BLUFs). Takes up to `max_articles_to_analyse` articles, builds a structured prompt, returns a 4-section Markdown report (Situation summary / Key developments / Entities to watch / Source quality note). Same retry/budget/run-record pattern as `bluf.py`.

### `intel/analyse/trends.py`
Entity frequency tracking and anomaly detection — no LLM, pure SQL + Python:
- `compute_entity_frequency(days=7)` — queries Article table, buckets entity mentions by day, returns `{entity: {count, mean_7d, std_7d}}`
- `detect_anomalies(current_freq, threshold_std=2.0)` — flags entities whose count exceeds `mean + threshold_std * std`; handles the zero-std case (flags if count > mean × threshold)
- `trend_summary(anomalies)` — formats as `## Trending entities` Markdown section; returns `""` if no anomalies (caller omits the section)

### `intel/analyse/rag.py`
On-demand RAG query with graceful ChromaDB fallback:
- `index_articles(articles, config)` — upserts article embeddings into ChromaDB `articles` collection; uses cosine space; silently returns 0 on any failure (ChromaDB not installed, embeddings unavailable, etc.)
- `query_archive(question, config, top_k=10)` — embeds question → ChromaDB query → Claude prompt with excerpts + source citations; falls back to `_keyword_fallback()` (SQLite keyword search) if ChromaDB is unavailable or empty
- `_keyword_fallback()` — matches first long word from question against Article title/content; returns list of citation-formatted excerpts

### `intel/cli.py` updates
- **`run`**: Added ChromaDB indexing after NER (`index_articles(filtered, config)`); added `--depth deep` mode that calls `generate_report()` per watch list after BLUFs; added trend analysis section (`compute_entity_frequency → detect_anomalies → trend_summary`) written into Markdown output; all three are wrapped in `try/except` so failures never abort a run
- **`query`**: Fully wired to `query_archive(question, config)`, prints answer to terminal
- **`feedback`**: Validates rating 1–5, looks up Article by ID, derives watch_list from `watch_list_ids` JSON, inserts `Feedback` record

### `intel/deliver/markdown.py` updates
`write_report()` now accepts two optional keyword-only params:
- `trend_text: str = ""` — inserted as a section after the run header (omitted if empty)
- `report_sections: dict | None = None` — `{wl_id: report_markdown}`; per-watchlist report inserted after BLUF, before Sources

---

## Design decisions

- `index_articles` uses `upsert` (not `add` + existence check) to avoid duplicate-ID errors on repeated runs
- `rag.py` imports `chromadb` lazily (inside `_chroma_client()`) so the module loads cleanly even if chromadb is not installed
- Trend detection uses total-window count vs mean/std of daily buckets. Works best with multi-day data. Zero-std case uses a multiplier threshold instead of z-score
- `trend_summary` returns `""` (not a section heading) when there are no anomalies, so `write_report` can omit the section cleanly with `if trend_text:`
- Deep reports skip gracefully (log warning, continue) on budget exhaustion or API failure — never abort the whole run

---

## Bugs fixed

- `tests/test_phase5.py::test_scraper_collector_extracts_articles` — hardcoded `article:published_time` date of `2026-05-12` fell outside the 48h lookback window as time passed. Fixed by using `datetime.utcnow().strftime(...)` for a dynamic date.

---

## Acceptance tests status

| Test | Result |
|---|---|
| `run --full` produces one BLUF section per active watch list | ✓ |
| `run --topic NAME` generates analysis only for that watch list | ✓ |
| `trend_summary` flags entity 3x above 7-day average | ✓ |
| `query` command prints a cited answer | ✓ |
| `report.py` uses `claude-sonnet-4-6` | ✓ |
| `bluf.py` uses `claude-haiku-4-5-20251001` | ✓ (unchanged) |
| `feedback` command inserts Feedback record | ✓ |
| Budget exhaustion raises RuntimeError (not crash) | ✓ |
| Missing API key raises clear error | ✓ |
