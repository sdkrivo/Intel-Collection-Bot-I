from __future__ import annotations
from pathlib import Path
import yaml

PROJECT_ROOT: Path = Path(__file__).parent.parent

REQUIRED_KEYS = ["anthropic_api_key", "db_path", "chromadb_path", "outputs_path"]

_config_cache: dict | None = None


def load_config() -> dict:
    """Load config.yaml from the project root. Raises on missing file or missing required keys."""
    global _config_cache

    config_path = PROJECT_ROOT / "config.yaml"

    if not config_path.exists():
        raise FileNotFoundError(
            f"config.yaml not found at {config_path}.\n"
            "Copy config.yaml.example to config.yaml and fill in your values."
        )

    with config_path.open(encoding="utf-8") as fh:
        data: dict = yaml.safe_load(fh) or {}

    missing = [k for k in REQUIRED_KEYS if k not in data or not data[k]]
    if missing:
        raise ValueError(
            f"config.yaml is missing or has empty required keys: {', '.join(missing)}\n"
            "See config.yaml.example for the full list of required fields."
        )

    _config_cache = data
    return data


def get(key: str, default=None):
    """Return a value from the loaded config. Loads config on first call."""
    global _config_cache
    if _config_cache is None:
        load_config()
    return _config_cache.get(key, default)
