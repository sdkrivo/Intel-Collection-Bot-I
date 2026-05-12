# INTEL — Geopolitical Intelligence Apparatus
## Project Specification & Spec-Driven Development Guide

> **How to use this document:** This is your single source of truth. Before writing any code, read the relevant section. After writing code, update the status fields. Every module has an acceptance test — if the test passes, the module is done. Do not move to the next phase until the current phase's acceptance tests all pass.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Guiding Principles](#2-guiding-principles)
3. [Folder Structure](#3-folder-structure)
4. [Technology Stack](#4-technology-stack)
5. [Data Models](#5-data-models)
6. [Configuration Spec](#6-configuration-spec)
7. [Phase 1 — Scaffold & Config](#7-phase-1--scaffold--config)
8. [Phase 2 — Database Schema](#8-phase-2--database-schema)
9. [Phase 3 — First Vertical Slice (RSS → Filter → BLUF)](#9-phase-3--first-vertical-slice)
10. [Phase 4 — Collection Layer Expansion](#10-phase-4--collection-layer-expansion)
11. [Phase 5 — Processing Layer Upgrade](#11-phase-5--processing-layer-upgrade)
12. [Phase 6 — Analysis Layer Upgrade](#12-phase-6--analysis-layer-upgrade)
13. [Phase 7 — Portability Hardening](#13-phase-7--portability-hardening)
14. [CLI Command Reference](#14-cli-command-reference)
15. [Error Handling Contract](#15-error-handling-contract)
16. [Cost Control Contract](#16-cost-control-contract)
17. [Build Log](#17-build-log)

---

## 1. Project Overview

**What it is:** A manually-invoked, locally-running intelligence aggregation and analysis tool. It collects from news feeds, government announcement portals, social media accounts, and public APIs; filters and ranks content by personal relevance; and produces BLUFs, structured reports, and trend signals using an LLM.

**What it is not:** A scheduled background daemon, a cloud service, a real-time alerting system, or a web app. It runs when you run it.

**Primary user:** One person, on Windows, with occasional moves to other machines via a zip bundle.

**Core constraint:** Near-zero ongoing infrastructure cost. All filtering, NER, and embedding work runs locally. LLM API is the only paid dependency, and token spend is governed per run.

---

## 2. Guiding Principles

These govern every design decision. When in doubt, refer back here.

| Principle | Implication |
|---|---|
| **Portable by default** | No running servers. File-based databases only. All deps bundled. |
| **LLM calls are expensive** | Filter aggressively before any API call. Batch everything. |
| **Vertical slices** | Each phase produces working output before widening. |
| **Config over code** | Sources, accounts, watch lists live in config/DB, not in code. |
| **Fail loudly, skip gracefully** | One broken source should never kill an entire run. |
| **Logs are first-class** | Every run writes a structured audit entry. |

---

## 3. Folder Structure

```
OA1/
│
├── bootstrap.bat                  # Windows setup script
├── bootstrap.sh                   # macOS/Linux setup script
├── config.yaml                    # User configuration (filled in once)
├── requirements.txt               # All Python dependencies
├── wheels/                        # Pre-downloaded pip wheels (for offline install)
│
├── data/
│   ├── intel.db                   # SQLite database (created on first run)
│   └── chromadb/                  # ChromaDB vector store (created on first run)
│
├── outputs/                       # All run outputs land here
│   ├── YYYY-MM-DD_full.md
│   ├── YYYY-MM-DD_topic_NAME.md
│   └── runs.log                   # Structured run audit log (JSONL)
│
├── intel/                         # Main package
│   ├── __init__.py
│   ├── cli.py                     # Entry point — all CLI commands
│   ├── config.py                  # Config loader
│   ├── db.py                      # Database init, models, migrations
│   │
│   ├── collect/
│   │   ├── __init__.py
│   │   ├── base.py                # BaseCollector abstract class
│   │   ├── rss.py                 # RSS/Atom collector
│   │   ├── scraper.py             # Web scraper
│   │   ├── gdelt.py               # GDELT API collector
│   │   ├── telegram.py            # Telegram channel collector
│   │   ├── twitter_nitter.py      # X/Twitter via Nitter RSS
│   │   ├── gov.py                 # Government portal collector
│   │   └── docs.py                # PDF/document ingestion
│   │
│   ├── process/
│   │   ├── __init__.py
│   │   ├── dedup.py               # Content hash deduplication
│   │   ├── filter.py              # Relevance filtering (keyword → embedding)
│   │   ├── ner.py                 # Named entity recognition
│   │   └── ranker.py              # Personal relevance ranking
│   │
│   ├── analyse/
│   │   ├── __init__.py
│   │   ├── bluf.py                # BLUF generator
│   │   ├── report.py              # Deep report writer
│   │   ├── trends.py              # Trend + anomaly detector
│   │   └── rag.py                 # On-demand RAG query interface
│   │
│   └── deliver/
│       ├── __init__.py
│       ├── markdown.py            # Markdown file writer
│       ├── pdf.py                 # PDF export
│       ├── push.py                # Telegram/Slack push
│       └── runlog.py              # Run audit logger
│
└── tests/
    ├── test_phase1.py
    ├── test_phase2.py
    ├── test_phase3.py
    └── ...
```

---

## 4. Technology Stack

| Layer | Library | Version | Purpose |
|---|---|---|---|
| CLI | `typer` | `>=0.12` | Command definitions, argument parsing |
| Config | `pyyaml` | `>=6.0` | config.yaml loader |
| HTTP | `httpx` | `>=0.27` | All outbound HTTP requests |
| RSS | `feedparser` | `>=6.0` | RSS and Atom feed parsing |
| Scraping | `beautifulsoup4` | `>=4.12` | HTML parsing |
| Scraping | `lxml` | `>=5.0` | Fast HTML/XML parser backend |
| Database | `peewee` | `>=3.17` | SQLite ORM |
| Embeddings | `sentence-transformers` | `>=3.0` | Local semantic embeddings |
| NER | `spacy` | `>=3.7` | Named entity recognition |
| Vector store | `chromadb` | `>=0.5` | Local file-based vector search |
| Telegram | `telethon` | `>=1.36` | Telegram MTProto client |
| PDF | `pymupdf` | `>=1.24` | PDF text extraction |
| LLM | `anthropic` | `>=0.28` | Claude API client |
| Output | `markdown` | `>=3.6` | Markdown utilities |

**Models to download once (run after bootstrap):**

```bash
python -m spacy download en_core_web_sm
```

sentence-transformers downloads `all-MiniLM-L6-v2` automatically on first use and caches it locally.

---

## 5. Data Models

These are the canonical definitions. All database tables and in-memory objects must match these exactly.

### 5.1 Source

```
id              INTEGER   PRIMARY KEY
url             TEXT      NOT NULL UNIQUE
name            TEXT      NOT NULL
type            TEXT      NOT NULL  -- 'rss' | 'scrape' | 'api' | 'gov' | 'doc'
credibility     REAL      DEFAULT 0.7  -- 0.0 to 1.0
active          BOOLEAN   DEFAULT TRUE
last_fetched    DATETIME  NULLABLE
created_at      DATETIME  NOT NULL
notes           TEXT      NULLABLE
```

### 5.2 Account

```
id              INTEGER   PRIMARY KEY
platform        TEXT      NOT NULL  -- 'telegram' | 'twitter' | 'gov_portal'
handle          TEXT      NOT NULL  -- username, channel ID, or URL
display_name    TEXT      NOT NULL
priority        INTEGER   DEFAULT 2  -- 1=always include, 2=normal, 3=low
active          BOOLEAN   DEFAULT TRUE
last_fetched    DATETIME  NULLABLE
created_at      DATETIME  NOT NULL
notes           TEXT      NULLABLE
```

### 5.3 Article

```
id              INTEGER   PRIMARY KEY
source_id       INTEGER   FK → Source.id  NULLABLE
account_id      INTEGER   FK → Account.id NULLABLE
url             TEXT      NULLABLE
title           TEXT      NOT NULL
content         TEXT      NOT NULL
summary         TEXT      NULLABLE  -- populated after LLM processing
published_at    DATETIME  NULLABLE
fetched_at      DATETIME  NOT NULL
content_hash    TEXT      NOT NULL UNIQUE  -- SHA256 of title+content
relevance_score REAL      NULLABLE  -- populated after filtering
entities        TEXT      NULLABLE  -- JSON: {persons:[], orgs:[], gpes:[]}
watch_list_ids  TEXT      NULLABLE  -- JSON: [1, 3] matched watch list IDs
source_type     TEXT      NOT NULL  -- mirrors Source.type or 'social'
priority_flag   BOOLEAN   DEFAULT FALSE  -- TRUE if from priority-1 account
```

### 5.4 WatchList

```
id              INTEGER   PRIMARY KEY
name            TEXT      NOT NULL UNIQUE
description     TEXT      NULLABLE
keywords        TEXT      NOT NULL  -- JSON: ["keyword1", "keyword2"]
entity_names    TEXT      NULLABLE  -- JSON: ["China", "TSMC"]
weight          REAL      DEFAULT 1.0  -- multiplier for relevance scoring
active          BOOLEAN   DEFAULT TRUE
created_at      DATETIME  NOT NULL
```

### 5.5 Run

```
id              INTEGER   PRIMARY KEY
mode            TEXT      NOT NULL  -- 'full' | 'topic'
topic           TEXT      NULLABLE  -- populated if mode='topic'
started_at      DATETIME  NOT NULL
finished_at     DATETIME  NULLABLE
articles_collected    INTEGER  DEFAULT 0
articles_filtered     INTEGER  DEFAULT 0
tokens_used           INTEGER  DEFAULT 0
estimated_cost_usd    REAL     DEFAULT 0.0
errors                TEXT     NULLABLE  -- JSON: ["error1", "error2"]
output_path           TEXT     NULLABLE
status          TEXT      DEFAULT 'running'  -- 'running' | 'done' | 'failed'
```

### 5.6 Feedback

```
id              INTEGER   PRIMARY KEY
article_id      INTEGER   FK → Article.id
rating          INTEGER   NOT NULL  -- 1 (not useful) to 5 (very useful)
watch_list_id   INTEGER   FK → WatchList.id NULLABLE
created_at      DATETIME  NOT NULL
notes           TEXT      NULLABLE
```

---

## 6. Configuration Spec

`config.yaml` must be present at the project root. It is never committed to version control. A `config.yaml.example` with all keys present but values blank ships with the bundle.

```yaml
# ── API Keys ──────────────────────────────────────────
anthropic_api_key: ""          # Required for analysis layer
telegram_api_id: ""            # Required for Telegram collection
telegram_api_hash: ""          # Required for Telegram collection

# ── Model Settings ────────────────────────────────────
llm_model: "claude-haiku-4-5-20251001"   # Use Haiku for BLUFs, Sonnet for reports
embedding_model: "all-MiniLM-L6-v2"      # Local, no API cost
spacy_model: "en_core_web_sm"            # Local, no API cost

# ── Cost Control ──────────────────────────────────────
max_tokens_per_run: 50000      # Hard cap. Run aborts if exceeded.
max_articles_to_analyse: 30    # Articles sent to LLM per run, after filtering
bluf_model: "claude-haiku-4-5-20251001"
report_model: "claude-sonnet-4-6"

# ── Collection Settings ───────────────────────────────
max_articles_per_source: 20    # Articles fetched per source per run
lookback_hours: 48             # Ignore articles older than this
nitter_instances:              # Fallback list for X/Twitter RSS
  - "https://nitter.net"
  - "https://nitter.privacydev.net"
  - "https://nitter.poast.org"

# ── Processing Settings ───────────────────────────────
relevance_threshold: 0.35      # Minimum cosine similarity to pass filter
keyword_boost: 0.15            # Added to score if keyword match found

# ── Paths ─────────────────────────────────────────────
db_path: "data/intel.db"
chromadb_path: "data/chromadb"
outputs_path: "outputs"

# ── Delivery ──────────────────────────────────────────
slack_webhook_url: ""          # Optional
telegram_bot_token: ""         # Optional — separate from collection token
telegram_chat_id: ""           # Your personal chat ID for delivery
```

---

## 7. Phase 1 — Scaffold & Config

**Goal:** A working project directory, a CLI that responds to commands, and a config loader. No data processing yet.

### 7.1 Tasks

- [ ] Create full folder structure as defined in Section 3
- [ ] Write `bootstrap.bat` and `bootstrap.sh`
- [ ] Write `requirements.txt` with all libraries from Section 4
- [ ] Write `config.yaml.example` with all keys from Section 6
- [ ] Implement `intel/config.py` — loads and validates `config.yaml`
- [ ] Implement `intel/cli.py` — registers all top-level commands (stubs OK)
- [ ] Write `tests/test_phase1.py`

### 7.2 Spec: `intel/config.py`

```python
# Public interface — these must exist and behave as described

config = load_config()
# Returns a dict parsed from config.yaml at project root.
# Raises FileNotFoundError with a helpful message if config.yaml is missing.
# Raises ValueError listing every missing required key if any required key is absent.
# Required keys: anthropic_api_key, db_path, chromadb_path, outputs_path

get(key, default=None)
# Dot-notation access: get("llm_model") → "claude-haiku-4-5-20251001"
```

### 7.3 Spec: `intel/cli.py`

Commands that must exist after Phase 1 (stubs that print "not yet implemented" are fine):

```
python -m intel.cli --help                  # Lists all commands
python -m intel.cli run --full              # Full run
python -m intel.cli run --topic "NAME"      # Targeted run
python -m intel.cli manage init             # Init database
python -m intel.cli manage add-source       # Add a source
python -m intel.cli manage add-account      # Add an account
python -m intel.cli manage add-watchlist    # Add a watch list
python -m intel.cli manage list-sources     # List all sources
python -m intel.cli manage list-accounts    # List all accounts
python -m intel.cli manage list-watchlists  # List all watch lists
python -m intel.cli query "your question"   # RAG query against archive
```

### 7.4 Acceptance Tests — Phase 1

All must pass before moving to Phase 2.

```
[ ] python -m intel.cli --help  exits with code 0 and lists all commands
[ ] python -m intel.cli run --full  prints "not yet implemented" without error
[ ] Deleting config.yaml and running any command raises a clear error message
[ ] A config.yaml missing anthropic_api_key raises a clear validation error
[ ] config.get("max_tokens_per_run") returns 50000
[ ] config.get("nonexistent_key", "default") returns "default"
```

---

## 8. Phase 2 — Database Schema

**Goal:** A fully initialised SQLite database with all tables, and `manage` commands that let you add and list sources, accounts, and watch lists.

### 8.1 Tasks

- [ ] Implement `intel/db.py` — all models using Peewee
- [ ] `manage init` command creates all tables
- [ ] `manage add-source` prompts for fields and inserts a source row
- [ ] `manage add-account` prompts for fields and inserts an account row
- [ ] `manage add-watchlist` prompts for fields and inserts a watch list row
- [ ] `manage list-sources` / `list-accounts` / `list-watchlists` print tables
- [ ] Write `tests/test_phase2.py`

### 8.2 Spec: `intel/db.py`

```python
# Public interface

init_db(db_path: str) -> None
# Creates the database file and all tables if they don't exist.
# Safe to call multiple times (idempotent).
# Called automatically at the start of every run command.

# Peewee model classes must exist and match Section 5 exactly:
Source, Account, Article, WatchList, Run, Feedback
```

### 8.3 Acceptance Tests — Phase 2

```
[ ] python -m intel.cli manage init  creates data/intel.db without error
[ ] Running manage init twice does not raise an error (idempotent)
[ ] manage add-source --name "Reuters" --url "https://feeds.reuters.com/reuters/worldNews" --type rss
    inserts a row visible in manage list-sources
[ ] manage add-watchlist --name "Taiwan strait" --keywords "Taiwan,TSMC,strait,PLA"
    inserts a row visible in manage list-watchlists
[ ] manage add-account --platform telegram --handle "@mod_russia" --display-name "Russian MoD"
    inserts a row visible in manage list-accounts
[ ] Article model enforces content_hash uniqueness — inserting a duplicate raises IntegrityError
```

---

## 9. Phase 3 — First Vertical Slice

**Goal:** One complete working pipeline: RSS → dedup → keyword filter → BLUF → Markdown output. Uses only sources already in the database.

### 9.1 Tasks

- [ ] Implement `intel/collect/base.py` — BaseCollector abstract class
- [ ] Implement `intel/collect/rss.py` — RSS/Atom collector
- [ ] Implement `intel/process/dedup.py` — content hash deduplication
- [ ] Implement `intel/process/filter.py` — keyword-only filter (Phase 3 version)
- [ ] Implement `intel/analyse/bluf.py` — BLUF generator
- [ ] Implement `intel/deliver/markdown.py` — Markdown writer
- [ ] Implement `intel/deliver/runlog.py` — run audit logger
- [ ] Wire `run --full` to execute this pipeline end-to-end
- [ ] Write `tests/test_phase3.py`

### 9.2 Spec: `intel/collect/base.py`

```python
class BaseCollector(ABC):
    def __init__(self, config: dict): ...

    @abstractmethod
    def collect(self, source: Source) -> list[dict]:
        # Returns a list of raw article dicts with keys:
        # title (str), content (str), url (str|None),
        # published_at (datetime|None), source_id (int)
        ...

    def run_all(self, sources: list[Source]) -> int:
        # Iterates sources, calls collect() on each,
        # writes articles to DB, returns total count inserted.
        # Each source wrapped in try/except — failures logged, not raised.
        ...
```

### 9.3 Spec: `intel/collect/rss.py`

```python
class RSSCollector(BaseCollector):
    def collect(self, source: Source) -> list[dict]:
        # Fetches source.url with feedparser.
        # Respects config lookback_hours — skips older entries.
        # Respects config max_articles_per_source.
        # Returns list of raw article dicts.
        # Raises nothing — returns [] on any error after logging.
        ...
```

### 9.4 Spec: `intel/process/dedup.py`

```python
def compute_hash(title: str, content: str) -> str:
    # Returns SHA256 hex of (title + content).strip().lower()

def deduplicate(articles: list[dict]) -> list[dict]:
    # Accepts raw article dicts from collectors.
    # Removes any whose content_hash already exists in Article table.
    # Returns only new articles.
    # Does not write to DB — caller does that.
```

### 9.5 Spec: `intel/process/filter.py` (Phase 3 version — keyword only)

```python
def keyword_score(article: dict, watch_lists: list[WatchList]) -> float:
    # Checks title + content for keyword matches across all active watch lists.
    # Returns score: 0.0 (no match) to 1.0 (all keywords matched).
    # Case-insensitive. Partial word matches count.

def filter_articles(articles: list[dict], threshold: float = 0.1) -> list[dict]:
    # Runs keyword_score on each article.
    # Attaches relevance_score and watch_list_ids to each dict.
    # Returns only articles scoring above threshold, sorted descending by score.
```

### 9.6 Spec: `intel/analyse/bluf.py`

```python
def generate_bluf(articles: list[dict], watch_list_name: str, config: dict) -> str:
    # Takes up to config["max_articles_to_analyse"] articles.
    # Builds a single prompt containing all article titles + first 500 chars of content.
    # Calls Anthropic API with config["bluf_model"].
    # Returns a BLUF string: 1 paragraph, max 150 words.
    # Raises RuntimeError on API failure after one retry.
    # Logs token usage to the current Run record.

BLUF_SYSTEM_PROMPT = """
You are an intelligence analyst producing Bottom Line Up Front (BLUF) summaries.
A BLUF states the single most important conclusion first, followed by 2-3 supporting
points. It is written for a reader who will act on it. Be specific, not generic.
Do not hedge. Do not repeat the question. Maximum 150 words.
"""
```

### 9.7 Spec: `intel/deliver/markdown.py`

```python
def write_report(run: Run, bluf_sections: list[dict], articles: list[dict]) -> str:
    # bluf_sections is a list of {watch_list_name: str, bluf: str, article_count: int}
    # Writes a Markdown file to outputs/{date}_{mode}.md
    # File structure:
    #   # Intel Run — {date}
    #   **Mode:** full | topic: NAME
    #   **Sources checked:** N  |  **Articles after filter:** N  |  **Tokens used:** N
    #   ---
    #   ## {watch_list_name}
    #   {bluf}
    #   ### Sources
    #   - [title](url) — {source_name} — {published_at}
    #   ...
    # Returns the output file path.
```

### 9.8 Spec: `intel/deliver/runlog.py`

```python
def log_run(run: Run) -> None:
    # Appends one JSONL line to outputs/runs.log
    # Each line: {"id": N, "mode": "...", "started_at": "...", "finished_at": "...",
    #             "articles_collected": N, "articles_filtered": N,
    #             "tokens_used": N, "estimated_cost_usd": 0.00, "status": "..."}
```

### 9.9 Acceptance Tests — Phase 3

```
[ ] Add 2 RSS sources via manage add-source. Run python -m intel.cli run --full.
    outputs/ contains a .md file with today's date.
[ ] The .md file contains at least one BLUF section.
[ ] outputs/runs.log contains one valid JSONL entry for the run.
[ ] Run twice in a row — second run inserts 0 new articles (dedup working).
[ ] Remove anthropic_api_key from config.yaml — run fails with a clear error
    before making any API call, not mid-run.
[ ] A source with an invalid URL is skipped; the run continues and logs the error.
```

---

## 10. Phase 4 — Collection Layer Expansion

**Goal:** All five collector types working. Social and government sources feeding the same pipeline.

### 10.1 Tasks — implement in this order

- [ ] `intel/collect/gov.py` — scrapes government press release pages
- [ ] `intel/collect/telegram.py` — reads public Telegram channels
- [ ] `intel/collect/gdelt.py` — queries GDELT API
- [ ] `intel/collect/twitter_nitter.py` — reads X accounts via Nitter RSS
- [ ] `intel/collect/docs.py` — extracts text from local PDF files
- [ ] Update `run --full` to call all active collectors in parallel
- [ ] Write `tests/test_phase4.py`

### 10.2 Spec: `intel/collect/gov.py`

```python
class GovCollector(BaseCollector):
    # Scrapes press release index pages.
    # Each Source of type 'gov' has a url pointing to the press release listing.
    # Uses httpx + BeautifulSoup to find <a> tags containing press release links.
    # Follows each link, extracts title + body text.
    # Sets article.priority_flag = True for all gov sources.
    # Respects lookback_hours by checking date text near each link.
```

### 10.3 Spec: `intel/collect/telegram.py`

```python
class TelegramCollector:
    # Uses telethon with session file stored at data/telegram.session
    # On first run, prompts for phone number and auth code (one-time setup).
    # collect(account: Account) -> list[dict]
    #   Fetches last N messages from account.handle (public channel username or ID).
    #   N = config["max_articles_per_source"]
    #   Filters by lookback_hours.
    #   Maps each message to article dict: title = first 100 chars, content = full text.
    # run_all(accounts: list[Account]) -> int
    #   Only processes accounts where platform == 'telegram'.
```

### 10.4 Spec: `intel/collect/gdelt.py`

```python
class GDELTCollector:
    # Queries https://api.gdeltproject.org/api/v2/doc/doc
    # Parameters: query terms from active watch lists, mode=artlist, format=json
    # No API key required.
    # Maps results to article dicts.
    # collect(watch_list: WatchList) -> list[dict]
    #   One call per active watch list.
    #   Uses watch_list.keywords as the query string.
```

### 10.5 Spec: `intel/collect/twitter_nitter.py`

```python
class NitterCollector(BaseCollector):
    # Iterates config["nitter_instances"] until one responds (200 OK).
    # Constructs RSS URL: {nitter_instance}/{handle}/rss
    # Falls through to feedparser like RSSCollector.
    # collect(account: Account) -> list[dict]
    #   account.handle is the Twitter username without @
    # Logs which Nitter instance was used.
```

### 10.6 Parallel Collection

```python
# In cli.py / run orchestration:
from concurrent.futures import ThreadPoolExecutor, as_completed

collectors = [RSSCollector, GovCollector, GDELTCollector, NitterCollector]
with ThreadPoolExecutor(max_workers=4) as ex:
    futures = {ex.submit(c(config).run_all, sources): c for c in collectors}
    for future in as_completed(futures):
        count = future.result()  # errors caught inside run_all, not here
```

### 10.7 Acceptance Tests — Phase 4

```
[ ] Add a Telegram channel. Run --full. Articles from that channel appear in output.
[ ] Add a government source (e.g. https://www.whitehouse.gov/briefing-room/press-briefings/).
    Articles appear with priority_flag = True in the DB.
[ ] GDELT returns results for at least one active watch list.
[ ] A Nitter instance being down causes fallback to the next instance, not a crash.
[ ] All collectors run in parallel — total wall-clock time is less than the sum of
    individual collector times (verify with --verbose flag showing per-collector timing).
```

---

## 11. Phase 5 — Processing Layer Upgrade

**Goal:** Replace keyword-only filtering with semantic embedding similarity. Add NER. Add personal relevance ranking.

### 11.1 Tasks

- [ ] Upgrade `intel/process/filter.py` with sentence-transformers embeddings
- [ ] Implement `intel/process/ner.py`
- [ ] Implement `intel/process/ranker.py`
- [ ] Integrate ChromaDB for article vector storage
- [ ] Write `tests/test_phase5.py`

### 11.2 Spec: `intel/process/filter.py` (Phase 5 upgrade)

```python
# Replaces Phase 3 keyword-only version.

def embed_texts(texts: list[str]) -> list[list[float]]:
    # Uses sentence-transformers with config["embedding_model"].
    # Model is loaded once and cached as a module-level singleton.
    # Returns list of embedding vectors.

def semantic_score(article_embedding: list[float],
                   watch_list_embeddings: list[list[float]]) -> float:
    # Returns max cosine similarity between article and any watch list embedding.
    # watch_list_embeddings are pre-computed from keywords + entity_names joined.

def filter_articles(articles: list[dict],
                    watch_lists: list[WatchList]) -> list[dict]:
    # 1. Embed all article (title + first 512 chars of content) texts in one batch.
    # 2. Embed all watch list texts (keywords + entity_names) — cache these between runs.
    # 3. Compute semantic_score for each article.
    # 4. Compute keyword_score (kept from Phase 3) as a secondary signal.
    # 5. Final score = semantic_score + (keyword_boost if keyword match else 0)
    # 6. Filter at config["relevance_threshold"].
    # 7. Attach score and matched watch_list_ids to each article dict.
    # 8. Return sorted descending by score.
```

### 11.3 Spec: `intel/process/ner.py`

```python
def extract_entities(text: str) -> dict:
    # Uses spaCy with config["spacy_model"], loaded once as singleton.
    # Returns: {"persons": [...], "orgs": [...], "gpes": [...], "events": [...]}
    # gpes = geopolitical entities (countries, cities, regions)
    # Deduplicates within each category. Limits each list to 20 items.

def run_ner_on_articles(articles: list[Article]) -> None:
    # Runs extract_entities on each article's content.
    # Updates article.entities in DB as JSON string.
    # Skips articles where entities is already populated.
```

### 11.4 Spec: `intel/process/ranker.py`

```python
def rank_articles(articles: list[dict], watch_lists: list[WatchList],
                  feedback_history: list[Feedback]) -> list[dict]:
    # Applies watch list weights to relevance scores.
    # Boosts priority_flag articles by 0.2.
    # Applies feedback adjustment: articles similar to highly-rated past articles
    #   get a small boost; similar to low-rated get a penalty.
    # Returns articles sorted by final_score descending.
    # Attaches final_score to each article dict.
```

### 11.5 Acceptance Tests — Phase 5

```
[ ] An article about "semiconductor export controls" matches watch list
    "Taiwan strait supply chains" even with no keyword overlap.
[ ] NER correctly identifies countries and organizations in a Reuters article.
[ ] Article from priority account scores higher than identical content from
    a low-credibility source.
[ ] Filter runs on 200 articles in under 10 seconds on CPU (no GPU).
[ ] Watch list embeddings are cached — second run does not recompute them.
```

---

## 12. Phase 6 — Analysis Layer Upgrade

**Goal:** Per-watch-list BLUFs, structured deep reports, trend detection, and on-demand RAG query.

### 12.1 Tasks

- [ ] Upgrade `intel/analyse/bluf.py` to generate per-watch-list BLUFs
- [ ] Implement `intel/analyse/report.py`
- [ ] Implement `intel/analyse/trends.py`
- [ ] Implement `intel/analyse/rag.py`
- [ ] Wire `query` CLI command to `rag.py`
- [ ] Write `tests/test_phase6.py`

### 12.2 Spec: `intel/analyse/report.py`

```python
def generate_report(articles: list[dict], watch_list: WatchList,
                    config: dict) -> str:
    # Groups articles by watch_list.
    # Builds a structured prompt with article summaries.
    # Uses config["report_model"] (Sonnet).
    # Returns a Markdown string with sections:
    #   ## Situation summary
    #   ## Key developments (bullet list, 5-10 items)
    #   ## Entities to watch
    #   ## Source quality note
    # Max 800 words.

REPORT_SYSTEM_PROMPT = """
You are a senior intelligence analyst writing a structured situation report.
Write for a reader who needs to make decisions, not a reader who wants background.
Lead with what changed, not what is. Flag uncertainty explicitly.
Use precise language. Avoid filler phrases. Maximum 800 words.
"""
```

### 12.3 Spec: `intel/analyse/trends.py`

```python
def compute_entity_frequency(days: int = 7) -> dict:
    # Queries Article table for articles in last N days.
    # Counts entity mentions across all articles.
    # Returns {entity_name: {"count": N, "mean_7d": X, "std_7d": Y}}

def detect_anomalies(current_freq: dict, threshold_std: float = 2.0) -> list[dict]:
    # Flags entities whose current count exceeds mean + (threshold_std * std).
    # Returns list of {entity, current_count, mean, std, z_score} dicts,
    # sorted by z_score descending.
    # Pure Python/SQL — no LLM call.

def trend_summary(anomalies: list[dict]) -> str:
    # Formats anomalies as a short Markdown section for inclusion in reports.
    # "## Trending entities\n- **China** — mentioned 34 times (3.2σ above baseline)"
```

### 12.4 Spec: `intel/analyse/rag.py`

```python
def query_archive(question: str, config: dict, top_k: int = 10) -> str:
    # 1. Embeds question using same model as filter.py.
    # 2. Queries ChromaDB for top_k most similar article chunks.
    # 3. Builds prompt: question + retrieved article excerpts with source citations.
    # 4. Calls Anthropic API with bluf_model.
    # 5. Returns answer string with inline citations: [Source Name, date]
    # 6. Prints answer to terminal (no file output for query mode).
```

### 12.5 Acceptance Tests — Phase 6

```
[ ] run --full produces one BLUF section per active watch list, not one global BLUF.
[ ] run --topic "Taiwan" only generates analysis for the Taiwan watch list.
[ ] trend_summary flags an entity that appears 3x more than its 7-day average.
[ ] query "What has Russia said about NATO in the last week?" returns a
    cited answer drawing from stored articles.
[ ] report.py uses claude-sonnet-4-6; bluf.py uses claude-haiku-4-5-20251001
    (verified via run log token counts showing different cost profiles).
```

---

## 13. Phase 7 — Portability Hardening

**Goal:** The zip bundle installs and runs correctly on a clean Windows machine in under 5 minutes, with no internet required after unzip.

### 13.1 Tasks

- [ ] Audit all file paths — replace any hardcoded strings with `pathlib.Path`
- [ ] Generate complete `wheels/` folder: `pip download -r requirements.txt -d wheels/`
- [ ] Test clean install on a VM or second machine
- [ ] Write `bundle.bat` — creates the distributable zip
- [ ] Add health check command: `python -m intel.cli status`
- [ ] Write `tests/test_phase7.py`

### 13.2 Spec: Path handling

```python
# Every module that references a file path must do this:
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent  # intel/ → project root
DB_PATH = PROJECT_ROOT / config.get("db_path", "data/intel.db")

# Never do this:
db_path = "C:\\Users\\me\\intel\\data\\intel.db"  # WRONG
db_path = "data/intel.db"                          # WRONG — relative to cwd
```

### 13.3 Spec: `python -m intel.cli status`

```
Prints a status table:
  Config file:        FOUND / MISSING
  Database:           FOUND (N articles, last run: DATE) / NOT INITIALISED
  ChromaDB:           FOUND / NOT INITIALISED
  Anthropic API key:  SET / MISSING
  Telegram session:   FOUND / NOT SET UP
  spaCy model:        INSTALLED / MISSING (run: python -m spacy download en_core_web_sm)
  Sources:            N active
  Watch lists:        N active
  Accounts:           N active
  Last run:           DATE — N articles — N tokens — $X.XX
```

### 13.4 Acceptance Tests — Phase 7

```
[ ] On a clean machine with only Python installed:
    unzip bundle → run bootstrap.bat → edit config.yaml → manage init → run --full
    produces output in under 5 minutes with no additional steps.
[ ] status command shows all green on a configured machine.
[ ] status command shows clear MISSING indicators on a fresh install before setup.
[ ] bundle.bat produces a zip under 500MB that passes the clean install test.
[ ] Moving the project folder to a different drive letter does not break any paths.
```

---

## 14. CLI Command Reference

Complete specification of every CLI command. Implement exactly as described.

```
intel.cli run --full
  Runs all active collectors, processes all articles, generates BLUFs for all
  active watch lists, writes Markdown output, logs run.

intel.cli run --topic NAME
  Runs all collectors but filters only for watch list matching NAME.
  Generates one BLUF and one report for that watch list only.

intel.cli run --depth [quick|deep]  (default: quick)
  quick: BLUFs only, uses Haiku model.
  deep:  BLUFs + full reports, uses Sonnet for reports.

intel.cli manage init
  Creates database and all tables. Safe to run multiple times.

intel.cli manage add-source
  Interactive prompts: name, url, type, credibility (0-1), notes.

intel.cli manage add-account
  Interactive prompts: platform, handle, display_name, priority (1-3), notes.

intel.cli manage add-watchlist
  Interactive prompts: name, description, keywords (comma-separated), entity_names, weight.

intel.cli manage list-sources [--active-only]
  Prints table of all sources.

intel.cli manage list-accounts [--active-only]
  Prints table of all accounts.

intel.cli manage list-watchlists
  Prints table of all watch lists.

intel.cli manage disable-source ID
  Sets source.active = False.

intel.cli manage disable-account ID
  Sets account.active = False.

intel.cli query "your question here"
  Runs RAG query against article archive. Prints answer with citations.

intel.cli feedback ARTICLE_ID RATING
  Records feedback (1-5) for an article. Updates ranker weights.

intel.cli status
  Prints system status table (see Phase 7 spec).
```

---

## 15. Error Handling Contract

Every module must follow these rules. No exceptions.

**Collectors:**
- Wrap each source/account fetch in `try/except Exception as e`
- Log error to current `Run.errors` list as `{"source": name, "error": str(e)}`
- Return `[]` — never re-raise
- A run with errors still completes and writes output

**Processing:**
- If embedding model fails to load, raise `RuntimeError` with install instructions
- If spaCy model is missing, raise `RuntimeError` with `python -m spacy download en_core_web_sm`
- Filter errors on individual articles: log and skip, do not abort

**Analysis:**
- Check token budget before any API call: if `estimated_tokens + used_tokens > max_tokens_per_run`, abort analysis and write what's been produced so far
- On API error: retry once after 5 seconds, then raise `RuntimeError`
- Always write partial output if analysis is aborted mid-way

**Database:**
- All writes wrapped in transactions
- Duplicate content_hash: catch `IntegrityError`, skip silently (not an error)

**Delivery:**
- Output directory created if it doesn't exist
- If Telegram/Slack push fails, log warning but do not fail the run

---

## 16. Cost Control Contract

These rules are non-negotiable. Implement them before any code makes an API call.

```python
class TokenBudget:
    def __init__(self, max_tokens: int):
        self.max_tokens = max_tokens
        self.used = 0

    def estimate(self, text: str) -> int:
        return len(text) // 4  # ~4 chars per token

    def check(self, estimated: int) -> bool:
        # Returns True if we can proceed, False if budget exceeded
        return (self.used + estimated) <= self.max_tokens

    def record(self, actual_tokens: int, model: str) -> float:
        # Records usage and returns estimated cost in USD
        self.used += actual_tokens
        # Pricing (update if Anthropic changes rates):
        rates = {
            "claude-haiku-4-5-20251001": 0.00025 / 1000,  # per token (blended)
            "claude-sonnet-4-6":   0.003 / 1000,
        }
        return actual_tokens * rates.get(model, 0.001 / 1000)
```

The `TokenBudget` instance must be passed to every analysis function. No analysis function may call the Anthropic API without first calling `budget.check()`.

---

## 17. Build Log

Use this section to track progress. Update it as you complete each phase.

```
Phase 1 — Scaffold & Config
  Status:     [ ] Not started  [ ] In progress  [ ] Complete
  Started:    ___________
  Completed:  ___________
  Notes:

Phase 2 — Database Schema
  Status:     [ ] Not started  [ ] In progress  [ ] Complete
  Started:    ___________
  Completed:  ___________
  Notes:

Phase 3 — First Vertical Slice
  Status:     [ ] Not started  [ ] In progress  [ ] Complete
  Started:    ___________
  Completed:  ___________
  Notes:

Phase 4 — Collection Expansion
  Status:     [ ] Not started  [ ] In progress  [ ] Complete
  Started:    ___________
  Completed:  ___________
  Notes:

Phase 5 — Processing Upgrade
  Status:     [ ] Not started  [ ] In progress  [ ] Complete
  Started:    ___________
  Completed:  ___________
  Notes:

Phase 6 — Analysis Upgrade
  Status:     [ ] Not started  [ ] In progress  [ ] Complete
  Started:    ___________
  Completed:  ___________
  Notes:

Phase 7 — Portability Hardening
  Status:     [ ] Not started  [ ] In progress  [ ] Complete
  Started:    ___________
  Completed:  ___________
  Notes:
```

---

*INTEL_SPEC.md — last updated at project creation. Update version and date when making structural changes.*
