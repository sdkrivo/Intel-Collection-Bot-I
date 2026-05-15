# INTEL CLI Commands

All commands run via:
```
.\.venv\Scripts\python.exe -m intel.cli <command> [options]
```

---

## `run` — Collect, filter, and analyse intelligence

| Flag | Description |
|---|---|
| `--full` | Run the full pipeline across all active watch lists |
| `--topic NAME` | Run for a single named watch list only |
| `--depth quick\|deep` | `quick` = BLUFs only (default); `deep` = BLUFs + reports (Phase 6+) |

Each run executes this pipeline in order:
1. All active collectors run **in parallel** (RSS, gov, OSINT scraper, GDELT, Nitter, Telegram, PDF)
2. New articles are deduplicated against the database by SHA256 content hash
3. Articles are **semantically filtered** using sentence-transformers embeddings against watch list keyword sets (falls back to keyword-only if model not available)
4. **Named entity recognition** (spaCy) runs on filtered articles and stores persons, orgs, GPEs, and events in the database
5. Articles are **ranked** by watch list weight × relevance score, with +0.2 boost for priority sources and feedback history adjustments
6. One **BLUF** is generated per watch list using the Claude API
7. A Markdown report is written to `outputs/` and (optionally) posted to Discord

**Examples:**
```powershell
# Full run — all watch lists
& .\.venv\Scripts\python.exe @("-m","intel.cli","run","--full")

# Single watch list
& .\.venv\Scripts\python.exe @("-m","intel.cli","run","--topic","Taiwan strait")
```
#see watchlists 
.\.venv\Scripts\python.exe -m intel.cli manage list-watchlists     
---

## `manage` — Manage sources, accounts, and watch lists

### `manage init`
Create the SQLite database and all tables. Safe to run multiple times.
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","init")
```

---

### `manage add-source`
Add a source. The `--type` flag determines which collector handles it.

| Flag | Required | Description |
|---|---|---|
| `--name` | Yes | Human-readable source name |
| `--url` | Yes | Feed URL, page URL, or local file path |
| `--type` | Yes | See source types table below |
| `--credibility` | No | Score 0.0–1.0 (default `0.7`) |
| `--notes` | No | Free-text notes; OSINT scraper sources can use JSON selector config (see below) |

**Source types:**

| Type | Collector | What to put in `--url` |
|---|---|---|
| `rss` | RSS/Atom feed parser | RSS or Atom feed URL |
| `gov` | Government press release scraper | Press release listing page URL |
| `scrape` | OSINT outlet scraper (BeautifulSoup4) | Article index page URL |
| `doc` | PDF text extractor | Local file path to a PDF |
| `api` | (reserved) | — |

**Examples:**
```powershell
# RSS feed
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-source","--name","Reuters World","--url","https://feeds.reuters.com/reuters/worldNews","--type","rss")

# Government source — priority_flag set automatically
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-source","--name","White House","--url","https://www.whitehouse.gov/briefing-room/statements-releases/","--type","gov")

# OSINT outlet — uses automatic CSS selector discovery
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-source","--name","Bellingcat","--url","https://www.bellingcat.com/news/","--type","scrape")

# OSINT outlet with custom selectors (in --notes as JSON)
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-source","--name","War on the Rocks","--url","https://warontherocks.com","--type","scrape","--notes","{""link_selector"": ""h2 a"", ""content_selector"": "".entry-content""}")

# Local PDF document
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-source","--name","RAND Report","--url","C:\Users\you\Documents\rand-report.pdf","--type","doc")
```

---

### `manage add-account`
Add a social media or Telegram account to monitor.

| Flag | Required | Description |
|---|---|---|
| `--platform` | Yes | `telegram` or `twitter` |
| `--handle` | Yes | Username or channel handle (without @) |
| `--display-name` | Yes | Human-readable name |
| `--priority` | No | `1` = always include (+0.2 relevance boost), `2` = normal (default), `3` = low |
| `--notes` | No | Optional notes |

**Examples:**
```powershell
# Telegram channel
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-account","--platform","telegram","--handle","rybar_en","--display-name","Rybar (EN)","--priority","1")

# Twitter/X account via Nitter
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-account","--platform","twitter","--handle","ElintNews","--display-name","ELINT News")
```

---

### `manage add-watchlist`
Create a watch list. Keywords and entity names drive both semantic embedding and keyword matching.

| Flag | Required | Description |
|---|---|---|
| `--name` | Yes | Watch list name (used in BLUF headers and Discord) |
| `--keywords` | Yes | Comma-separated keyword list |
| `--description` | No | Optional description |
| `--entity-names` | No | Comma-separated named entities (countries, organisations, people) — included in semantic embedding |
| `--weight` | No | Relevance score multiplier applied during ranking (default `1.0`) |

Higher `--weight` values cause articles matching this watch list to rank above equally-scored articles from lower-weight lists. Use this to prioritise your most critical topics.

**Example:**
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-watchlist","--name","Taiwan strait","--keywords","Taiwan,TSMC,PLA,strait,semiconductor","--entity-names","Taiwan,China,PLA,TSMC","--weight","1.5")
```

---

### `manage list-sources`
Print a table of all sources.

| Flag | Description |
|---|---|
| `--active-only` | Show only sources with `active = true` |

---

### `manage list-accounts`
Print a table of all social media accounts.

| Flag | Description |
|---|---|
| `--active-only` | Show only active accounts |

---

### `manage list-watchlists`
Print a table of all watch lists with keywords and weights.

---

### `manage disable-source SOURCE_ID`
Set a source to inactive so it is skipped during collection.
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","disable-source","1")
```

---

### `manage disable-account ACCOUNT_ID`
Set an account to inactive so it is skipped during collection.

---

## `query QUESTION`
*(Phase 6+)* Run a semantic RAG query against the stored article archive and print a cited answer.
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","query","What is the current status of Taiwan Strait tensions?")
```

---

## `feedback ARTICLE_ID RATING`
Record relevance feedback for an article (1 = not useful, 5 = very useful). Ratings are used by the ranker to boost or penalise future articles from the same watch lists once ≥ 3 ratings exist for a list.
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","feedback","42","4")
```

---

## `status`
*(Phase 7+)* Print system status: config, database row counts, model availability, last run summary.

---

## OSINT scraper selector config

For `scrape`-type sources, the scraper automatically tries common CSS selectors to find article links (`article a`, `h2 a`, etc.) and extract body content. If a site has an unusual layout, pass a JSON object in `--notes` to override:

```json
{"link_selector": "div.card a.title", "content_selector": "div.article-body"}
```

Both keys are optional — omit either to keep the automatic behaviour for that step.

**Known-working OSINT outlets (no custom config needed):**
- Bellingcat (`https://www.bellingcat.com/news/`)
- War on the Rocks (`https://warontherocks.com`)
- The Diplomat (`https://thediplomat.com`)
- RFERL (`https://www.rferl.org`)
- Lawfare (`https://www.lawfaremedia.org`)
- Just Security (`https://www.justsecurity.org`)

---

## PowerShell note
PowerShell 5.1 parses `--` flags as operators. Always use array splatting:
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","<command>","--flag","value")
```
