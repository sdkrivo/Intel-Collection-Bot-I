# Phase 3 Build Log — INTEL
**Date:** 2026-05-10  
**Phase:** 3 — First Vertical Slice  
**Status:** Complete — all 34 tests pass (11 Phase 1 + 11 Phase 2 + 12 Phase 3)

---

## What was built

The full pipeline is now wired end-to-end: RSS → dedup → keyword filter → BLUF (via Claude API) → Markdown output → Discord push → run log.

Running `python -m intel.cli run --full` now:
1. Fetches articles from every active RSS source
2. Deduplicates against the DB (SHA256 of title+content)
3. Filters articles by keyword match across all active watch lists
4. Generates one BLUF per watch list using `claude-haiku-4-5-20251001`
5. Writes `outputs/YYYY-MM-DD_full.md`
6. POSTs a summary + per-watch-list embeds to the Discord webhook
7. Appends one JSONL line to `outputs/runs.log`

---

## Decisions & Rationale

### 1. `PROJECT_ROOT` must be accessed dynamically, not imported statically
`from intel.config import PROJECT_ROOT` creates a module-level binding that is immune to `monkeypatch.setattr(cfg, "PROJECT_ROOT", ...)`. All path resolution in `cli.py`, `markdown.py`, and `runlog.py` now uses `cfg.PROJECT_ROOT` (attribute lookup on the module object) so tests can redirect the root at runtime. This is the correct pattern for any value that tests need to swap.

### 2. Keyword scoring: fraction of total keywords, not per-watch-list
`keyword_score` divides matched keywords by total keywords across ALL watch lists. This means a 6-keyword watch list where 2 match scores 2/6 = 0.33. With the Phase 3 default threshold of 0.1, even a single keyword match in a 10-keyword list passes (0.1 ≥ 0.1). Phase 5 replaces this with semantic similarity — the Phase 3 threshold is intentionally permissive to avoid missing relevant articles.

### 3. Discord push: zero-crash guarantee
`push_run_to_discord` wraps the entire httpx call in try/except and prints a warning on failure. Discord delivery is never allowed to fail a run. Embeds are capped at 10 (Discord's limit): 1 summary + up to 9 watch-list BLUFs.

### 4. TokenBudget lives in `bluf.py` for now
The spec calls for passing TokenBudget to every analysis function. Phase 3 only has one analysis function (BLUF), so the class is defined in `bluf.py`. Phase 6 will move it to a shared `intel/analyse/budget.py` when report.py and trends.py also need it.

### 5. Article dicts built from DB via source_map lookup
Rather than using Peewee JOINs (which have edge-case NULL FK behaviour), `source_name` is resolved in cli.py by building `{source_id: name}` dict from `Source.select()` and looking up each article. Clean, predictable, zero extra queries per article.

### 6. Filter threshold: 0.1 hardcoded for Phase 3
`config["relevance_threshold"]` (0.35) is designed for Phase 5 semantic cosine similarity. Using it for keyword fraction scoring would be too strict (e.g. a 6-keyword list would require 2+ matches). Phase 3 uses the function default of 0.1. Phase 5 will wire the config value.

### 7. `datetime.utcnow()` deprecation warnings
Python 3.13 emits DeprecationWarning for `utcnow()`. These are warnings only — all tests pass. Deferred to a cleanup commit before Phase 4 since fixing them requires propagating `timezone.utc` through every layer (db.py defaults, cli.py, collectors, tests). Filed as a known issue.

### 8. HTML stripping in RSS collector
Feed entries often contain HTML in `summary` and `content` fields. `beautifulsoup4` + `lxml` are used to strip tags (already declared dependencies). Falls back to a simple regex strip if bs4 is unavailable, so the collector is importable on a fresh install before `pip install` completes.

---

## New modules

| Module | What it does |
|---|---|
| `intel/collect/base.py` | `BaseCollector` abstract class; `run_all()` handles hash/dedup/insert loop |
| `intel/collect/rss.py` | `RSSCollector` — feedparser, lookback_hours cutoff, HTML stripping |
| `intel/process/dedup.py` | SHA256 content hash; DB-backed deduplication |
| `intel/process/filter.py` | Keyword relevance scoring; returns scored+sorted article list |
| `intel/analyse/bluf.py` | `generate_bluf()` + `TokenBudget` class; one retry on API error |
| `intel/deliver/markdown.py` | `write_report()` → `outputs/YYYY-MM-DD_full.md` |
| `intel/deliver/runlog.py` | `log_run()` → appends JSONL to `outputs/runs.log` |
| `intel/deliver/push.py` | `push_run_to_discord()` → Discord webhook with summary + BLUF embeds |

## Updated modules

| Module | What changed |
|---|---|
| `intel/cli.py` | `run --full` / `run --topic` fully wired; `_resolve_path` uses `cfg.PROJECT_ROOT` |
| `intel/deliver/markdown.py` | Uses `cfg.PROJECT_ROOT` (not static import) |
| `intel/deliver/runlog.py` | Uses `cfg.PROJECT_ROOT` (not static import) |
| `tests/test_phase1.py` | Updated stub test → `test_run_full_executes_pipeline` |

---

## Packages installed (Phase 3)

```
feedparser==6.0.12
httpx==0.28.1
beautifulsoup4==4.14.3
lxml==6.1.0
anthropic==0.100.0
```

---

## Acceptance Tests

```
[x] Run --full → outputs/ contains .md file dated today
[x] .md file contains at least one BLUF section (## {watch_list_name})
[x] outputs/runs.log has valid JSONL with status=done
[x] Run twice → second run inserts 0 new articles (dedup working)
[x] Missing API key → exits before any feedparser.parse() call
[x] Invalid URL source → skipped; run continues and good sources produce output
```

All 34 pytest tests pass:
```
tests/test_phase1.py  — 11/11 ✓
tests/test_phase2.py  — 11/11 ✓
tests/test_phase3.py  — 12/12 ✓
```

---

## Ready for Phase 4

Collection layer expansion. Implement in order per spec:
1. `intel/collect/gov.py` — government press release scraper
2. `intel/collect/telegram.py` — Telethon client for public channels
3. `intel/collect/gdelt.py` — GDELT API (no key required)
4. `intel/collect/twitter_nitter.py` — X/Twitter via Nitter RSS
5. `intel/collect/docs.py` — PDF text extraction (pymupdf)
6. Parallel collection via `ThreadPoolExecutor` in cli.py

**Before Phase 4:** you can run the live pipeline now:
```
.\.venv\Scripts\python.exe -m intel.cli run --full
```
Check Discord for the BLUF embed and `outputs/` for the markdown file.

---

## Post-Phase-3 Modifications (2026-05-04)

Three enhancements applied after Phase 3 acceptance tests passed, before Phase 4.

### 1. Inline citations in BLUFs (`intel/analyse/bluf.py`)
- `BLUF_SYSTEM_PROMPT` updated to instruct the model: "After each factual claim, cite the source publication in square brackets, e.g. [BBC World]. Use the source names provided with each article."
- Article entries in the user message now include the source publication prefix: `[BBC World] Title\nsnippet` so the model can produce accurate citations.

### 2. Source links in Discord embeds (`intel/deliver/push.py`, `intel/cli.py`)
- `cli.py`: added `"articles": wl_arts` to each `bluf_sections` dict so downstream delivery functions have access to the per-watch-list article list.
- `push.py`: each BLUF embed now includes a `📰 Sources` field listing up to 8 clickable `[Title](url) — Source Name` links. Field value is trimmed to Discord's 1024-char limit.

### 3. CLI reference (`COMMANDS.md`)
Created `COMMANDS.md` at project root. Documents every command and flag with usage examples and a note on the PowerShell array-splatting workaround required in PS 5.1.
