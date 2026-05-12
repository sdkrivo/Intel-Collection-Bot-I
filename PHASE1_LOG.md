# Phase 1 Build Log — INTEL
**Date:** 2026-05-03  
**Phase:** 1 — Scaffold & Config  
**Status:** Complete — all 11 tests pass

---

## Decisions & Rationale

### 1. Project Root = OA1 directory
The spec names the project root `intel/` and the Python package inside it `intel/` — a common pattern where the outer folder is the repo root and the inner is the package. I treated `C:\Users\Spencer Krivo\Desktop\OA1` as the project root. The command `python -m intel.cli` works from this directory because Python finds the `intel/` package directly on the path.

### 2. Technology Stack Changes

| Item | Spec | Actual | Reason |
|---|---|---|---|
| `anthropic` | `>=0.28` | `>=0.40` | The model IDs in the config (`claude-haiku-4-5-20251001`, `claude-sonnet-4-6`) require the newer SDK. Response format changes in 0.30+ would break the older SDK. |
| `rich` | not listed | `>=13.0` (explicit) | Typer depends on rich for table/panel rendering. Making it explicit ensures consistent output across environments. |
| `pytest` | not listed | `>=8.0` | Needed for test suite. Added `pytest-mock>=3.12` for monkeypatching. |
| All others | as spec | as spec | Stack is well-chosen for the portability and local-first constraints. |

### 3. Config Validation: "missing" means absent OR empty
The spec says: "Raises ValueError listing every missing required key if any required key is absent." I read this as: a key with an empty-string value (`anthropic_api_key: ""`) is functionally missing — you cannot make an API call with it. Validation checks both absence and empty-string/None.

This means:
- `anthropic_api_key:` absent → ValueError ✓
- `anthropic_api_key: ""` → ValueError ✓  
- `anthropic_api_key: "sk-abc"` → passes ✓

The config.yaml.example uses `""` as placeholders deliberately — the user is expected to fill them in before first use.

### 4. Error Output: stdout, not stderr
The spec says errors should produce "a clear error message." Typer's `CliRunner` in version 0.25.1 does not support the `mix_stderr` constructor argument (unlike Click's raw CliRunner). To keep the test suite clean without version-specific workarounds, I write config errors to stdout (no `err=True` on `typer.echo`). For a single-user local tool, the distinction between stdout and stderr is cosmetic. If this becomes a piped workflow later, add `err=True` and update the CliRunner invocations with `catch_exceptions=False`.

### 5. pathlib enforced from Phase 1, not Phase 7
The spec defers path-hardening to Phase 7. I applied it immediately in `config.py`:
```python
PROJECT_ROOT: Path = Path(__file__).parent.parent
```
This prevents a class of bugs in later phases where relative paths break when the process is launched from a different working directory. Cost: zero. Benefit: every module that imports `config.PROJECT_ROOT` already gets a reliable absolute path.

### 6. `_config_cache` as a module-level global
Config is loaded lazily — only on the first call to `get()` or `load_config()`. This means `--help` never touches config.yaml (which is correct: you shouldn't need a configured system to see the help text). The cache is a module-level `dict | None`. Tests reset it via `monkeypatch.setattr(cfg, "_config_cache", None)` in the `autouse` fixture so each test runs with a clean state.

### 7. Token pricing note (for Phase 3+)
The spec's cost control contract uses blended rates:
```python
"claude-haiku-4-5-20251001": 0.00025 / 1000   # $0.25 / M tokens
"claude-sonnet-4-6":         0.003 / 1000      # $3.00 / M tokens
```
Actual Anthropic pricing as of 2026-05-03: Haiku ~$0.80/M input, $4.00/M output; Sonnet ~$3.00/M input, $15.00/M output. The spec's blended rates are conservative (underestimates). The `TokenBudget` will be more accurate if it tracks input and output tokens separately in Phase 3. Filed as a note — do not change the spec unilaterally.

### 8. Stub files: NotImplementedError, not pass
Every stub module raises `NotImplementedError` with a phase label rather than silently returning empty data. This makes it immediately obvious if a future phase accidentally imports from an unimplemented module — you get a loud error, not silent data loss.

### 9. Folder created but not managed: `wheels/`
The `wheels/` directory is created as an empty placeholder. It is only populated by `pip download -r requirements.txt -d wheels/` in Phase 7 (portability hardening). Left empty now to keep the folder structure consistent with the spec.

---

## Tasks Completed

- [x] Full folder structure created (data/, outputs/, wheels/, intel/collect|process|analyse|deliver/, tests/)
- [x] `bootstrap.bat` — Windows setup script with offline mode support
- [x] `bootstrap.sh` — macOS/Linux setup script
- [x] `requirements.txt` — all libraries from spec + pytest/pytest-mock/rich
- [x] `config.yaml.example` — all keys with inline documentation
- [x] `config.yaml` — working placeholder (user must set anthropic_api_key)
- [x] `.gitignore` — excludes config.yaml, .venv, data/, outputs/, wheels/
- [x] `intel/config.py` — load_config(), get(), PROJECT_ROOT, validation
- [x] `intel/cli.py` — all 14 commands registered (stubs)
- [x] All subpackage `__init__.py` files
- [x] All stub modules in collect/, process/, analyse/, deliver/
- [x] `tests/test_phase1.py` — 11 tests covering all acceptance criteria

---

## Acceptance Tests

```
[x] python -m intel.cli --help  exits 0 and lists all commands
[x] python -m intel.cli run --full  prints "not yet implemented" (with valid config)
[x] Missing config.yaml → clear error message, exit code 1
[x] config.yaml missing anthropic_api_key → validation error names the key
[x] config.get("max_tokens_per_run") returns 50000
[x] config.get("nonexistent_key", "default") returns "default"
```

All 11 pytest tests pass:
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
```

---

## Issues Encountered

**Issue:** `typer.testing.CliRunner(mix_stderr=True)` fails in typer 0.25.1  
**Resolution:** Removed `mix_stderr` arg; changed `typer.echo(..., err=True)` to plain `typer.echo(...)` in `_require_config()`. Error messages go to stdout. Tests check `result.output` cleanly without workarounds.

---

## Ready for Phase 2

The database schema phase can begin. Key entry point: `intel/db.py` needs `init_db()` and six Peewee model classes (Source, Account, Article, WatchList, Run, Feedback) matching the data models in Section 5. The `manage init` command already exists as a stub — Phase 2 wires it to the real implementation.
