# Phase 2 Build Log — INTEL
**Date:** 2026-05-04  
**Phase:** 2 — Database Schema  
**Status:** Complete — all 22 tests pass (11 Phase 1 + 11 Phase 2)

---

## Decisions & Rationale

### 1. Peewee version: 4.0.5 (latest)
The spec requires `peewee>=3.17`. The latest release (4.0.5) was installed. No API breakage observed — all Phase 2 patterns (deferred init, `create_tables(safe=True)`, model field types) work identically. Updated `requirements.txt` if needed in Phase 7.

### 2. Deferred database initialisation pattern
Peewee's `SqliteDatabase(None)` creates an uninitialised database proxy. `init_db()` calls `_db.init(path)` to bind it to the actual file. This is Peewee's recommended pattern for applications where the database path is only known at runtime (from config). Key behaviour:
- Close before re-init: `init_db()` closes any open connection before calling `_db.init()`, making it safely idempotent and also testable (each test gets a fresh temp path).
- `create_tables(TABLES, safe=True)`: the `safe=True` flag translates to `CREATE TABLE IF NOT EXISTS`, so calling `manage init` twice is a true no-op on the DB side.

### 3. `type` column name vs Python built-in
The spec data model names the Source column `type`. Python's built-in `type` can't be used as a CLI parameter name, so the CLI uses `source_type` as the Python variable and maps it to `--type` via `typer.Option(..., "--type", ...)`. The Peewee column is still named `type` in the DB (Peewee uses the attribute name as the column name by default, but I set it explicitly via `TextField()` — Peewee maps `Source.type` → column `type`). ✓

### 4. Path resolution: absolute vs relative
Config's `db_path` is `"data/intel.db"` (relative) in production, but tests inject an absolute `tmp_path`. The helper `_resolve_path()` in `cli.py` checks `Path.is_absolute()` and falls back to `PROJECT_ROOT / relative_path`. This handles both cases without any test-specific code paths.

### 5. `datetime.utcnow()` deprecation warnings
Python 3.12+ warns that `datetime.utcnow()` is deprecated. The warnings appear both from our code and from Peewee's internals (line 6636 in peewee.py). These are `DeprecationWarning` only, not errors — all tests pass. Resolution deferred to Phase 3: will replace with `datetime.now(timezone.utc)` across the codebase.

### 6. DB import at module level in cli.py
`cli.py` imports from `intel.db` at the top level (not lazy). This means `python -m intel.cli --help` now requires Peewee to be installed. Since `bootstrap.bat` installs all dependencies before first use, this is acceptable. The benefit is cleaner code and better IDE support. If offline `--help` becomes a requirement, convert to lazy imports inside each function.

### 7. CliRunner: no `mix_stderr`
Same as Phase 1 — typer's CliRunner does not accept `mix_stderr`. Removed from test setup.

### 8. Table ordering in TABLES list
`TABLES = [Source, Account, WatchList, Article, Run, Feedback]`
Ordering matters for foreign key integrity during table creation. `Article` references `Source` and `Account`, so those come first. `Feedback` references `Article` and `WatchList`, so it comes last. ✓

---

## Tasks Completed

- [x] `intel/db.py` — all 6 Peewee models (Source, Account, WatchList, Article, Run, Feedback)
- [x] `init_db(db_path)` — deferred init, idempotent, creates parent dirs
- [x] `manage init` — calls `init_db`, prints confirmation
- [x] `manage add-source` — CLI flags + interactive prompt fallback, stores row
- [x] `manage add-account` — CLI flags + interactive prompt fallback, stores row
- [x] `manage add-watchlist` — keywords/entity_names stored as JSON arrays
- [x] `manage list-sources` — formatted text table, `--active-only` filter
- [x] `manage list-accounts` — formatted text table, `--active-only` filter
- [x] `manage list-watchlists` — formatted text table with keyword preview
- [x] `manage disable-source` / `manage disable-account` — sets `active=False`
- [x] `_resolve_path()` helper — handles relative and absolute db paths
- [x] `tests/test_phase2.py` — 11 tests covering all spec acceptance criteria

---

## Acceptance Tests

```
[x] manage init  creates data/intel.db without error
[x] Running manage init twice does not raise an error (idempotent)
[x] manage add-source --name "Reuters" --url "..." --type rss
    inserts a row visible in manage list-sources
[x] manage add-watchlist --name "Taiwan strait" --keywords "Taiwan,TSMC,strait,PLA"
    inserts a row visible in manage list-watchlists
[x] manage add-account --platform telegram --handle "@mod_russia" --display-name "Russian MoD"
    inserts a row visible in manage list-accounts
[x] Article model enforces content_hash uniqueness — inserting a duplicate raises IntegrityError
```

All 22 pytest tests pass (11 Phase 1 + 11 Phase 2):
```
tests/test_phase1.py::test_help_exits_zero PASSED
tests/test_phase1.py::test_help_lists_manage_subcommands PASSED
tests/test_phase1.py::test_run_full_prints_not_implemented PASSED
tests/test_phase1.py::test_missing_config_file_raises_clear_error PASSED
tests/test_phase1.py::test_missing_required_key_raises_validation_error PASSED
tests/test_phase1.py::test_config_get_max_tokens PASSED
tests/test_phase1.py::test_config_get_default_for_missing_key PASSED
tests/test_phase1.py::test_config_get_none_default_for_missing_key PASSED
tests/test_phase1.py::test_load_config_returns_dict PASSED
tests/test_phase1.py::test_config_file_not_found_raises_file_not_found PASSED
tests/test_phase1.py::test_empty_required_key_raises_value_error PASSED
tests/test_phase2.py::test_manage_init_creates_db_file PASSED
tests/test_phase2.py::test_manage_init_idempotent PASSED
tests/test_phase2.py::test_add_source_visible_in_list PASSED
tests/test_phase2.py::test_list_sources_empty PASSED
tests/test_phase2.py::test_add_watchlist_visible_in_list PASSED
tests/test_phase2.py::test_watchlist_keywords_stored_as_json PASSED
tests/test_phase2.py::test_watchlist_entity_names_stored_as_json PASSED
tests/test_phase2.py::test_add_account_visible_in_list PASSED
tests/test_phase2.py::test_article_content_hash_unique PASSED
tests/test_phase2.py::test_all_tables_created PASSED
tests/test_phase2.py::test_source_url_unique PASSED
```

---

## Issues Encountered

**Issue:** `peewee` not yet installed in the venv.  
**Resolution:** `pip install peewee` — installed 4.0.5. No API breakage.

**Issue:** `CliRunner(mix_stderr=False)` fails in typer 0.25.1 (same as Phase 1).  
**Resolution:** Removed `mix_stderr` arg. Tests check `result.output` cleanly.

**Issue:** `datetime.utcnow()` DeprecationWarning in Python 3.13.  
**Resolution:** Warnings only, not errors. Deferred to Phase 3 cleanup.

---

## Ready for Phase 3

The first vertical slice phase can begin. Entry points:
- `intel/collect/base.py` — BaseCollector abstract class
- `intel/collect/rss.py` — RSS/Atom collector using feedparser
- `intel/process/dedup.py` — SHA256 content-hash deduplication
- `intel/process/filter.py` — keyword-only relevance filter (Phase 3 version)
- `intel/analyse/bluf.py` — BLUF generator via Anthropic API
- `intel/deliver/markdown.py` — output file writer
- `intel/deliver/runlog.py` — JSONL run audit logger
- Wire `run --full` to execute the full pipeline end-to-end

**Before starting Phase 3:** add at least one RSS source to the database:
```
python -m intel.cli manage init
python -m intel.cli manage add-source --name "Reuters World" --url "https://feeds.reuters.com/reuters/worldNews" --type rss
python -m intel.cli manage add-watchlist --name "Test" --keywords "China,Russia,NATO,Taiwan"
```
Then run Phase 3 pipeline tests against real RSS data.
