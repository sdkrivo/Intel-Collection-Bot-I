# Phase 7 Log — Portability Hardening

**Date completed:** 2026-05-14
**Tests:** 23 new (test_phase7.py) → 111 total passing

---

## What was built

### Path audit
Full scan of `intel/**/*.py`. All modules already use `pathlib.Path` and `cfg.PROJECT_ROOT /` for path resolution:
- `intel/config.py` — `config_path = PROJECT_ROOT / "config.yaml"` ✓
- `intel/cli.py` — `_resolve_path(config, key, default)` anchors all config paths to PROJECT_ROOT ✓
- `intel/deliver/markdown.py` and `runlog.py` — resolve outputs_path via `cfg.PROJECT_ROOT /` ✓
- `intel/analyse/rag.py` — `_chroma_client()` resolves chromadb_path via `cfg.PROJECT_ROOT /` ✓
- `intel/collect/telegram.py` — session path via `cfg.PROJECT_ROOT / "data" / "telegram.session"` ✓
- `intel/collect/docs.py` — uses `Path(source.url)` which is the user-supplied file path ✓

No hardcoded absolute paths found anywhere.

### `intel/cli.py` — `status` command
Fully implemented (replaces the "not yet implemented" stub). Outputs a formatted status table:
```
  INTEL — System Status
  ──────────────────────────────────────────────────────
  Config file:           FOUND / MISSING / INVALID
  Anthropic API key:     SET / MISSING
  Database:              FOUND (N articles, last run: DATE) / NOT INITIALISED
  ChromaDB:              FOUND / NOT INITIALISED
  Telegram session:      FOUND / NOT SET UP
  spaCy model:           INSTALLED / MISSING (run: python -m spacy download ...)
  ──────────────────────────────────────────────────────
  Sources (active):      N
  Watch lists (active):  N
  Accounts (active):     N
  ──────────────────────────────────────────────────────
  Last run:              DATE — N articles — N tokens — $X.XX
```

Design decisions:
- Never raises — wraps every section in try/except so a broken component doesn't crash the table
- Works pre-bootstrap (config missing → shows MISSING for affected sections, still prints the table)
- DB opened via `init_db()` only if the DB file exists (avoids creating an empty DB during status check)
- spaCy loaded via `spacy.load(spacy_model)` — shows MISSING with install hint on ImportError/OSError

### `bundle.bat`
Creates a distributable zip (`intel-bundle.zip`) for clean-machine deployment:
1. Downloads all dependency wheels to `wheels/` via `pip download`
2. Uses `robocopy` to stage files excluding `.venv/`, `data/`, `outputs/`, `config.yaml`, `.git/`, `__pycache__/`
3. Zips the staging directory via `Compress-Archive`
4. Cleans up the staging directory

The resulting bundle contains all source code + pre-downloaded wheels. The recipient runs `bootstrap.bat`, which uses the local `wheels/` folder for offline installation (no internet needed).

---

## Acceptance test status

| Test | Result |
|---|---|
| `status` shows FOUND on configured machine | ✓ |
| `status` shows MISSING on fresh install (no config) | ✓ |
| `status` shows NOT INITIALISED when DB doesn't exist | ✓ |
| `status` never crashes, even when nothing is set up | ✓ |
| `status` shows MISSING for empty API key | ✓ |
| No hardcoded Windows user paths in source | ✓ |
| No hardcoded Unix home paths in source | ✓ |
| `PROJECT_ROOT` resolves to project directory | ✓ |
| config.yaml lookup uses PROJECT_ROOT | ✓ |
| `_resolve_path` anchors to PROJECT_ROOT | ✓ |
| All sections shown in status output | ✓ |
| `bundle.bat` created for distributable zip | ✓ |
