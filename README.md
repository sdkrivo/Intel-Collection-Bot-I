# INTEL — Geopolitical Intelligence Apparatus

Experimental project and feasibility study for what is hypothetically possible using AI. A precursor to future projects. 
A locally-run, manually-invoked tool that aggregates news and signals from multiple sources, filters them by personal relevance, and produces concise intelligence summaries using Claude.

Run it when you want a brief. It produces no background processes, no scheduled tasks, and no cloud infrastructure.

---

## What it does

Each run:

1. **Collects** from all active sources in parallel — RSS feeds, government press release pages, GDELT, X/Twitter via Nitter, Telegram channels, and local PDF documents
2. **Deduplicates** against previously seen articles using content hashing
3. **Filters** articles by keyword relevance against your watch lists
4. **Generates a BLUF** (Bottom Line Up Front) per watch list using the Claude API
5. **Writes** a Markdown report to `outputs/` with inline source citations
6. **Posts** a summary embed to Discord (optional)
7. **Logs** a structured audit entry to `outputs/runs.log`

All filtering runs locally. The only network cost is the Claude API call for analysis.

---

## Requirements

- Python 3.11 or later
- An [Anthropic API key](https://console.anthropic.com/)
- Telegram API credentials (optional — only needed for Telegram collection)

---

## Setup

### 1. Run the bootstrap script

```bat
bootstrap.bat
```

This creates a virtual environment, installs all dependencies, downloads the spaCy model, creates `data/` and `outputs/` directories, and copies `config.yaml.example` to `config.yaml`.

### 2. Edit `config.yaml`

Open `config.yaml` and fill in at minimum:

```yaml
anthropic_api_key: "sk-ant-..."
```

For Telegram collection, also set:

```yaml
telegram_api_id: "12345678"
telegram_api_hash: "your_hash_here"
```

For Discord delivery, set:

```yaml
discord_webhook_url: "https://discord.com/api/webhooks/..."
```

Everything else has sensible defaults.

### 3. Initialise the database

```powershell
.\.venv\Scripts\python.exe -m intel.cli manage init
```

### 4. Add sources and watch lists

Add an RSS feed:
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-source","--name","Reuters World","--url","https://feeds.reuters.com/reuters/worldNews","--type","rss")
```

Add a government source:
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-source","--name","White House","--url","https://www.whitehouse.gov/briefing-room/statements-releases/","--type","gov")
```

Add a watch list:
```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","manage","add-watchlist","--name","Taiwan strait","--keywords","Taiwan,TSMC,PLA,strait,semiconductor")
```

### 5. Run

```powershell
& .\.venv\Scripts\python.exe @("-m","intel.cli","run","--full")
```

Output lands in `outputs/YYYY-MM-DD_full.md`.

---

## Key commands

| Command | Description |
|---|---|
| `run --full` | Full run across all active watch lists |
| `run --topic NAME` | Run for one named watch list only |
| `manage init` | Create / reset the database |
| `manage add-source` | Add an RSS, gov, or doc source |
| `manage add-account` | Add a Telegram or Twitter account |
| `manage add-watchlist` | Create a keyword watch list |
| `manage list-sources` | Show all sources |
| `manage list-watchlists` | Show all watch lists |
| `manage disable-source ID` | Deactivate a source |

See `COMMANDS.md` for the full reference and PowerShell syntax notes.

---

## Output

Each run produces:

- `outputs/YYYY-MM-DD_full.md` — Markdown report with one BLUF section per watch list and source links
- `outputs/runs.log` — JSONL audit log (one line per run: timestamps, article counts, token usage, cost)

---

## Project layout

```
OA1/
├── config.yaml          # Your configuration (not committed)
├── data/intel.db        # SQLite database (created on first init)
├── outputs/             # Reports and run log
├── intel/
│   ├── collect/         # RSS, gov, GDELT, Nitter, Telegram, PDF collectors
│   ├── process/         # Deduplication and relevance filtering
│   ├── analyse/         # BLUF generation (Claude API)
│   └── deliver/         # Markdown writer, Discord push, run log
└── tests/               # Pytest suite (45 tests across 4 phases)
```

---

## Cost

A typical full run with 30 articles costs roughly $0.001–$0.005 using `claude-haiku-4-5-20251001`. Token spend is capped per run by `max_tokens_per_run` in `config.yaml` (default: 50,000 tokens).
