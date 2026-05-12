from __future__ import annotations
import json
from pathlib import Path

from intel import config as cfg


def _dt_str(dt) -> str | None:
    if dt is None:
        return None
    return dt.isoformat() if hasattr(dt, "isoformat") else str(dt)


def log_run(run) -> None:
    outputs_str = cfg.get("outputs_path", "outputs")
    outputs_dir = Path(outputs_str)
    if not outputs_dir.is_absolute():
        outputs_dir = cfg.PROJECT_ROOT / outputs_dir
    outputs_dir.mkdir(parents=True, exist_ok=True)

    entry = {
        "id": run.id,
        "mode": run.mode,
        "topic": run.topic,
        "started_at": _dt_str(run.started_at),
        "finished_at": _dt_str(run.finished_at),
        "articles_collected": run.articles_collected,
        "articles_filtered": run.articles_filtered,
        "tokens_used": run.tokens_used,
        "estimated_cost_usd": run.estimated_cost_usd,
        "status": run.status,
        "output_path": run.output_path,
    }
    log_file = outputs_dir / "runs.log"
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
