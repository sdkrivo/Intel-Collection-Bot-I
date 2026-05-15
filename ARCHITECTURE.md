# INTEL — Application Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLI  (intel/cli.py)                            │
│   run --full  │  run --topic  │  manage  │  query  │  feedback  │  status   │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    │
        ┌───────────────────────────▼───────────────────────────┐
        │                    CONFIG  (config.py)                 │
        │        config.yaml — API keys, thresholds, paths       │
        └───────────────────────────┬───────────────────────────┘
                                    │
┌───────────────────────────────────▼───────────────────────────────────────┐
│                         COLLECT  (intel/collect/)                          │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────────┐  │
│  │RSSCollector │  │GovCollector │  │ScraperColl. │  │  GDELTCollector │  │
│  │  (rss.py)   │  │  (gov.py)   │  │(scraper.py) │  │   (gdelt.py)    │  │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────────┘  │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐                        │
│  │NitterColl.  │  │TelegramColl.│  │ DocCollector│                        │
│  │(twitter_    │  │(telegram.py)│  │  (docs.py)  │                        │
│  │ nitter.py)  │  └─────────────┘  └─────────────┘                        │
│  └─────────────┘                                                           │
│                    All run in parallel (ThreadPoolExecutor)                 │
└───────────────────────────────────┬───────────────────────────────────────┘
                                    │ raw articles
┌───────────────────────────────────▼───────────────────────────────────────┐
│                        DATABASE  (intel/db.py)                             │
│                         SQLite via Peewee ORM                              │
│  ┌──────────┐  ┌───────────┐  ┌───────────┐  ┌──────────┐  ┌──────────┐  │
│  │ Article  │  │  Source   │  │ WatchList │  │ Account  │  │   Run    │  │
│  └──────────┘  └───────────┘  └───────────┘  └──────────┘  └──────────┘  │
│  ┌──────────┐  ┌───────────┐                                               │
│  │ Feedback │  │ChromaDB   │  ← vector store (data/chromadb/)              │
│  └──────────┘  └───────────┘                                               │
└───────────────────────────────────┬───────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼───────────────────────────────────────┐
│                        PROCESS  (intel/process/)                           │
│                                                                            │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  dedup.py — content-hash deduplication before DB insert              │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  filter.py — semantic (all-MiniLM-L6-v2) + keyword scoring           │  │
│  │              per-watch-list max ratio · relevance_threshold: 0.35    │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  ner.py — spaCy (en_core_web_sm) entity extraction                   │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  ranker.py — feedback-weighted article ranking                       │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
└───────────────────────────────────┬───────────────────────────────────────┘
                                    │ filtered + ranked articles
┌───────────────────────────────────▼───────────────────────────────────────┐
│                        ANALYSE  (intel/analyse/)                           │
│                                                                            │
│  ┌──────────────────────┐  ┌──────────────────────┐  ┌─────────────────┐  │
│  │      bluf.py         │  │      report.py        │  │   trends.py     │  │
│  │  per-watch-list BLUF │  │  deep per-WL report   │  │ entity freq +   │  │
│  │  via Claude Haiku    │  │  via Claude Sonnet    │  │ anomaly detect  │  │
│  └──────────────────────┘  └──────────────────────┘  └─────────────────┘  │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │  rag.py — ChromaDB index + query_archive (Claude-answered Q&A)       │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
│                         Anthropic API (Claude)                              │
└───────────────────────────────────┬───────────────────────────────────────┘
                                    │ BLUFs + trend text + report sections
┌───────────────────────────────────▼───────────────────────────────────────┐
│                        DELIVER  (intel/deliver/)                           │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────┐  ┌──────────┐  │
│  │   markdown.py    │  │    push.py        │  │ pdf.py   │  │runlog.py │  │
│  │  outputs/*.md    │  │  Discord webhook  │  │ PDF out  │  │runs.log  │  │
│  └──────────────────┘  └──────────────────┘  └──────────┘  └──────────┘  │
└────────────────────────────────────────────────────────────────────────────┘
```

## Data flow summary

```
Sources / APIs
     │
     ▼
Collect (parallel threads)
     │  raw articles
     ▼
Deduplicate  ──►  SQLite DB
     │
     ▼
Filter  (semantic embeddings + keyword scoring vs. WatchLists)
     │  relevant articles
     ▼
NER + Rank
     │
     ├──► ChromaDB index
     │
     ▼
Analyse
  ├── BLUF per watch list   (Haiku)
  ├── Deep report per WL    (Sonnet, --depth deep)
  └── Trend / anomaly scan
     │
     ▼
Deliver
  ├── Markdown report  (outputs/YYYY-MM-DD_*.md)
  ├── Discord push
  └── Run log          (outputs/runs.log)
```

## Watch lists (37 active)
| Category | Watch lists |
|---|---|
| Geopolitical | Global watch, Taiwan strait |
| Battery metals | Lithium, Cobalt, Nickel, Manganese, Graphite |
| Rare earths | Rare Earth Elements, Scandium |
| Semicon / tech metals | Gallium, Germanium, Indium, Tellurium, Silicon, Hafnium |
| Energy / nuclear | Uranium, Vanadium |
| Structural metals | Titanium, Chromium, Niobium, Tantalum, Tungsten, Beryllium |
| Industrial minerals | Fluorspar, Barite, Bauxite, Zirconium, Zinc, Tin, Copper, Magnesium |
| Minor metals | Platinum Group Metals, Antimony, Bismuth, Arsenic, Cesium, Rubidium |

## Key config knobs (`config.yaml`)
| Setting | Default | Effect |
|---|---|---|
| `relevance_threshold` | 0.35 | Min semantic score to pass filter |
| `keyword_boost` | 0.15 | Added to semantic score on keyword hit |
| `embedding_model` | all-MiniLM-L6-v2 | Sentence-transformer model |
| `lookback_hours` | 48 | Article age window for filter |
| `max_articles_to_analyse` | 30 | Cap on articles sent to Claude per WL |
| `bluf_model` | claude-haiku-4-5 | Model for BLUF generation |
| `report_model` | claude-sonnet-4-6 | Model for deep reports |
