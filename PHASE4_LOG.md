# Phase 4 Build Log — INTEL
**Date:** 2026-05-11
**Phase:** 4 — Collection Layer Expansion
**Status:** Complete — all 45 tests pass (11 Phase 1 + 11 Phase 2 + 12 Phase 3 + 11 Phase 4)

---

## What was built

All five new collector types are implemented and wired into the pipeline via `ThreadPoolExecutor(max_workers=4)`. A full run now collects from RSS feeds, government press release pages, GDELT, X/Twitter via Nitter, Telegram channels, and local PDF files — all in parallel.

---

## Decisions & Rationale

### 1. Thread-local DB connections via `_db.connect(reuse_if_open=True)`
Peewee's `SqliteDatabase` stores connection state in a `threading.local()` object by default. Each thread in the `ThreadPoolExecutor` pool gets its own connection when it calls `_db.connect(reuse_if_open=True)`. This was added to `BaseCollector.run_all()` so all `BaseCollector` subclasses get this behaviour automatically. `TelegramCollector` and `GDELTCollector` (which override `run_all`) already did this.

### 2. Collector dispatch by source/account type
Collectors are paired with filtered lists at the call site in `cli.py`:
- `RSSCollector` → sources where `type == "rss"`
- `GovCollector` → sources where `type == "gov"`
- `DocCollector` → sources where `type == "doc"`
- `GDELTCollector` → all active watch lists (no sources needed — GDELT is a query API)
- `NitterCollector` → accounts where `platform == "twitter"`
- `TelegramCollector` → accounts where `platform == "telegram"`

Collectors with an empty arg list are dropped before submission to the executor, so unused collector types add zero overhead.

### 3. Error aggregation across all collectors
Previously a single `collector.errors` list was checked. With six collectors, errors are gathered post-run by iterating `all_collector_instances` and extending a shared `all_errors` list. This is written to `run_record.errors` as a single JSON array.

### 4. GovCollector marks `priority_flag=True`
All articles from `gov`-type sources receive `priority_flag = True`, matching the spec. This allows the Phase 5 ranker to boost them by +0.2.

### 5. NitterCollector: instance fallback
`_find_instance()` iterates `nitter_instances` from config, returns the first that responds with HTTP 200. If all fail it returns `None` and `collect()` appends to `self.errors` and returns `[]`. No crash.

### 6. TelegramCollector: no-op without credentials
If `telegram_api_id` or `telegram_api_hash` is absent from config, `collect()` returns `[]` immediately. First-time setup (phone number auth) only occurs when valid credentials exist.

### 7. DocCollector: lazy pymupdf import
`import fitz` is deferred to inside `collect()`. If pymupdf is not installed the error is caught, logged, and `[]` is returned — the run continues with other collectors.

---

## New modules

| Module | What it does |
|---|---|
| `intel/collect/gov.py` | Scrapes government press release listing pages via httpx + BeautifulSoup; sets `priority_flag=True` |
| `intel/collect/telegram.py` | Reads public Telegram channels via Telethon MTProto client |
| `intel/collect/gdelt.py` | Queries GDELT DOC 2.0 API; one call per active watch list; no API key required |
| `intel/collect/twitter_nitter.py` | Reads X/Twitter accounts via Nitter RSS proxy with instance fallback |
| `intel/collect/docs.py` | Extracts text from local PDF files via pymupdf |

## Updated modules

| Module | What changed |
|---|---|
| `intel/collect/base.py` | Added `_db.connect(reuse_if_open=True)` to `run_all()` for thread safety |
| `intel/cli.py` | Replaced single `RSSCollector` call with `ThreadPoolExecutor` parallel dispatch across all collector types |

---

## Acceptance Tests

```
[x] GovCollector marks all articles with priority_flag = True
[x] GovCollector returns [] and logs error on network failure
[x] GDELTCollector returns article dicts from API response
[x] GDELTCollector skips API call when watch list has empty keywords
[x] NitterCollector falls back to second instance when first is down
[x] NitterCollector returns [] (no crash) when all instances are down
[x] NitterCollector collects tweets from a working Nitter instance
[x] TelegramCollector returns [] without making any calls when credentials absent
[x] DocCollector returns [] and logs error when file path does not exist
[x] run --full calls all relevant collector types in parallel
[x] gov articles stored in DB have priority_flag = True
```

All 45 pytest tests pass:
```
tests/test_phase1.py  — 11/11 ✓
tests/test_phase2.py  — 11/11 ✓
tests/test_phase3.py  — 12/12 ✓
tests/test_phase4.py  — 11/11 ✓
```

---

## Ready for Phase 5

Processing layer upgrade:
1. Upgrade `filter.py` with sentence-transformers semantic embeddings
2. Implement `ner.py` via spaCy
3. Implement `ranker.py` with watch list weights + feedback history
4. Integrate ChromaDB for vector storage
