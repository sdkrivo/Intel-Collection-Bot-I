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

**Examples:**
```powershell
# Full run — all watch lists
& .\.venv\Scripts\python.exe @("-m","intel.cli","run","--full")

# Single watch list
& .\.venv\Scripts\python.exe @("-m","intel.cli","run","--topic","Global watch")
```

---

## `manage` — Manage sources, accounts, and watch lists

### `manage init`
Create the SQLite database and all tables. Safe to run multiple times.
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","init")
```

---

### `manage add-source`
Add an RSS, scrape, API, or government source.

| Flag | Required | Description |
|---|---|---|
| `--name` | Yes | Human-readable source name |
| `--url` | Yes | Feed or page URL |
| `--type` | Yes | `rss`, `scrape`, `api`, `gov`, or `doc` |
| `--credibility` | No | Score 0.0–1.0 (default `0.7`) |
| `--notes` | No | Optional free-text notes |

**Example:**
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-source","--name","BBC World","--url","https://feeds.bbci.co.uk/news/world/rss.xml","--type","rss")
```

---

### `manage add-account`
Add a Telegram, Twitter, or government portal account to monitor.

| Flag | Required | Description |
|---|---|---|
| `--platform` | Yes | `telegram`, `twitter`, or `gov_portal` |
| `--handle` | Yes | Username or handle |
| `--display-name` | Yes | Human-readable name |
| `--priority` | No | `1`=always, `2`=normal (default), `3`=low |
| `--notes` | No | Optional free-text notes |

---

### `manage add-watchlist`
Create a watch list with keywords that trigger article matching.

| Flag | Required | Description |
|---|---|---|
| `--name` | Yes | Watch list name (used in BLUF headers and Discord) |
| `--keywords` | Yes | Comma-separated keyword list |
| `--description` | No | Optional description |
| `--entity-names` | No | Comma-separated named entities (organisations, people, places) |
| `--weight` | No | Relevance multiplier (default `1.0`) |

**Example:**
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-watchlist","--name","Global watch","--keywords","China,Russia,NATO,Taiwan,Iran,sanctions")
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
Print a table of all watch lists with their keywords.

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
*(Phase 7+)* Run a RAG query against the stored article archive and print a cited answer.
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","query","What is the current status of Taiwan Strait tensions?")
```

---

## `feedback ARTICLE_ID RATING`
*(Phase 7+)* Record relevance feedback for an article (1 = not useful, 5 = very useful) to improve future ranking.

---

## `status`
*(Phase 4+)* Print system status: config loaded, database row counts, last run summary.

---

## PowerShell note
PowerShell 5.1 parses `--` flags as operators. Always use array splatting:
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","<command>","--flag","value")
```
