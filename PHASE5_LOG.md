# Phase 5 Build Log — INTEL
**Date:** 2026-05-12
**Phase:** 5 — Processing Layer Upgrade + OSINT Scraper
**Status:** Complete — all 62 tests pass (11 P1 + 11 P2 + 12 P3 + 11 P4 + 17 P5)

---

## What was built

### Processing layer upgrade
The keyword-only filter from Phase 3 is replaced with a semantic embedding pipeline using `sentence-transformers`. NER via spaCy now runs on all filtered articles and stores structured entity data in the DB. A personal relevance ranker reorders articles using watch list weights, source priority flags, and feedback history before BLUFs are generated.

### New feature: OSINT scraper (`intel/collect/scraper.py`)
A configurable `ScraperCollector` that targets general OSINT outlets and analysis sites (e.g. Bellingcat, War on the Rocks, RAND, The Diplomat, RFERL). Any source with `type = "scrape"` feeds through it. The scraper uses progressive CSS selector discovery on index pages and structured content extraction on article pages. A source's `notes` field can optionally carry a JSON config to override selectors for sites with unusual layouts.

---

## Decisions & Rationale

### 1. Semantic scoring with graceful keyword fallback
`filter_articles` first tries to load the sentence-transformers model and embed all article texts + watch list keyword sets in one batch. If the model is unavailable (not installed, not yet downloaded, or any exception during init), it falls back transparently to the Phase 3 keyword-fraction scoring. The threshold used depends on which path was taken: `config["relevance_threshold"]` (0.35) for semantic, `0.1` for keyword fallback. This means the tool stays fully functional on machines without torch installed.

### 2. Watch list embeddings cached as module-level dict
Watch list texts (joined keywords + entity_names) are expensive to re-embed on every run. They are cached in `_wl_embedding_cache: dict[str, list[float]]` at the module level, keyed by `"{wl.id}|{wl.keywords}|{wl.entity_names}"`. The cache key includes content, so editing a watch list's keywords automatically invalidates the entry. Cache persists across `filter_articles` calls within a process but resets on restart (no stale-data risk).

### 3. Final score = semantic + keyword_boost
`final_score = semantic_score + keyword_boost if keyword matched else 0`. `keyword_boost` defaults to 0.15 (config-driven). This rewards articles that score well semantically AND hit a keyword directly, without making keyword matching mandatory.

### 4. NER: spaCy singleton + per-article skip if already populated
`_get_nlp()` loads the spaCy model once and caches it as a module-level singleton. `run_ner_on_articles()` skips articles where `entities` is already populated, making it idempotent and safe to call repeatedly. NER failure (model not installed) raises `RuntimeError` with the download command; cli.py catches this and prints a warning, continuing the run without entities.

### 5. Ranker: weights × score + priority boost + feedback adjustment
`rank_articles` computes `final_score = base_score × max_watch_list_weight + 0.2 (if priority_flag) + feedback_boost`. The feedback boost applies only when a watch list has ≥ 3 feedback ratings; each rating point above/below neutral (3) contributes ±0.05. This threshold prevents one outlier rating from skewing results. Final scores are capped at 1.5 to prevent unbounded inflation.

### 6. OSINT ScraperCollector: progressive selector discovery
The scraper tries CSS selectors in order of specificity (`article a`, `.post a`, `h2 a`, …) and stops at the first that yields links with >20-char anchor text. If no structured selector matches, it falls back to all same-domain links passing the length filter. Article dates are read from `<meta property="article:published_time">` and friends; articles older than `lookback_hours` are skipped. A source's `notes` JSON can specify `link_selector` and `content_selector` to handle sites with atypical markup (e.g. `{"link_selector": ".article-card a", "content_selector": ".article-text"}`).

### 7. numpy as explicit dependency
`semantic_score` uses numpy for vectorised cosine similarity. numpy is listed as an implicit dependency of sentence-transformers but is now installed explicitly since `semantic_score` imports it directly even when the full model isn't available.

---

## New / updated modules

| Module | Change |
|---|---|
| `intel/process/filter.py` | Full rewrite — semantic embeddings + keyword fallback; module-level cache |
| `intel/process/ner.py` | Full implementation — spaCy singleton, `extract_entities`, `run_ner_on_articles` |
| `intel/process/ranker.py` | Full implementation — weight × score + priority + feedback |
| `intel/collect/scraper.py` | New — OSINT outlet scraper via BeautifulSoup4 |
| `intel/cli.py` | Added `ScraperCollector` to parallel dispatch; wired NER and ranker after filter step |

---

## Packages installed (Phase 5)

```
numpy==2.4.4
```

sentence-transformers and spaCy are listed in requirements.txt and install via `bootstrap.bat`. The models download on first use:
```
# Sentence embeddings (auto-downloads all-MiniLM-L6-v2 on first run)
# spaCy NER model:
python -m spacy download en_core_web_sm
```

---

## Acceptance Tests

```
[x] semantic_score returns 1.0 for identical embeddings
[x] semantic_score returns 0.0 for orthogonal embeddings
[x] filter_articles attaches relevance_score and watch_list_ids using semantic scoring
[x] filter_articles falls back to keyword scoring when model unavailable
[x] Watch list embeddings are cached — second call does not recompute them
[x] extract_entities identifies GPE (country/region) entities
[x] extract_entities identifies ORG entities
[x] extract_entities identifies PERSON entities
[x] run_ner_on_articles skips articles that already have entities populated
[x] rank_articles: higher watch list weight → higher final_score
[x] rank_articles: priority_flag=True adds +0.2 to final_score
[x] rank_articles: positive feedback history boosts matched articles
[x] ScraperCollector extracts articles from OSINT outlet index page
[x] ScraperCollector returns [] and logs error on connection failure
[x] run --full calls ScraperCollector when 'scrape' sources exist
[x] run --full completes end-to-end with NER and ranker in the pipeline
```

All 62 pytest tests pass:
```
tests/test_phase1.py  — 11/11 ✓
tests/test_phase2.py  — 11/11 ✓
tests/test_phase3.py  — 12/12 ✓
tests/test_phase4.py  — 11/11 ✓
tests/test_phase5.py  — 17/17 ✓
```

---

## Ready for Phase 6

Analysis layer upgrade:
1. Per-watch-list BLUFs (already in place since Phase 3 post-mod)
2. `intel/analyse/report.py` — structured deep report using Sonnet
3. `intel/analyse/trends.py` — entity frequency anomaly detection
4. `intel/analyse/rag.py` — ChromaDB-backed on-demand query
5. Wire `query` CLI command to `rag.py`
