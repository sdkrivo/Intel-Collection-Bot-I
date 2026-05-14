"""Entity frequency tracking and anomaly detection."""
from __future__ import annotations
import json
import math
from datetime import datetime, timedelta


def compute_entity_frequency(days: int = 7) -> dict:
    """Count entity mentions in articles from the last N days.

    Returns {entity: {"count": total, "mean_7d": avg_per_day, "std_7d": daily_std}}
    """
    from intel.db import Article

    cutoff = datetime.utcnow() - timedelta(days=days)
    recent_arts = list(Article.select().where(Article.fetched_at >= cutoff))

    # daily[entity][bucket] — bucket 0 = most recent day
    daily: dict[str, list[int]] = {}

    for art in recent_arts:
        if not art.entities:
            continue
        try:
            ents = json.loads(art.entities)
        except (json.JSONDecodeError, TypeError):
            continue

        if art.fetched_at:
            age = (datetime.utcnow() - art.fetched_at).days
            bucket = min(max(age, 0), days - 1)
        else:
            bucket = days - 1

        for category in ("persons", "orgs", "gpes", "events"):
            for name in ents.get(category, []):
                name = name.strip()
                if not name:
                    continue
                if name not in daily:
                    daily[name] = [0] * days
                daily[name][bucket] += 1

    result: dict[str, dict] = {}
    for name, buckets in daily.items():
        total = sum(buckets)
        mean = total / days
        variance = sum((b - mean) ** 2 for b in buckets) / days
        std = math.sqrt(variance)
        result[name] = {
            "count": total,
            "mean_7d": round(mean, 2),
            "std_7d": round(std, 2),
        }

    return result


def detect_anomalies(current_freq: dict, threshold_std: float = 2.0) -> list[dict]:
    """Flag entities whose count exceeds mean + threshold_std * std.

    Returns list of {entity, current_count, mean, std, z_score} sorted by z_score desc.
    """
    anomalies: list[dict] = []

    for entity, stats in current_freq.items():
        count = stats["count"]
        mean = stats["mean_7d"]
        std = stats["std_7d"]

        if std == 0:
            if mean == 0 and count > 0:
                anomalies.append({
                    "entity": entity,
                    "current_count": count,
                    "mean": mean,
                    "std": std,
                    "z_score": 999.0,
                })
            elif mean > 0 and count > mean * threshold_std:
                anomalies.append({
                    "entity": entity,
                    "current_count": count,
                    "mean": mean,
                    "std": std,
                    "z_score": round(count / mean, 2),
                })
        else:
            z = (count - mean) / std
            if z >= threshold_std:
                anomalies.append({
                    "entity": entity,
                    "current_count": count,
                    "mean": round(mean, 2),
                    "std": round(std, 2),
                    "z_score": round(z, 2),
                })

    anomalies.sort(key=lambda x: x["z_score"], reverse=True)
    return anomalies


def trend_summary(anomalies: list[dict]) -> str:
    """Format anomalies as a Markdown section.

    Returns empty string if no anomalies.
    """
    if not anomalies:
        return ""

    lines = ["## Trending entities", ""]
    for item in anomalies[:10]:
        entity = item["entity"]
        count = item["current_count"]
        z = item["z_score"]
        if z >= 999.0:
            sigma_str = "(no prior baseline)"
        else:
            sigma_str = f"({z:.1f}σ above baseline)"
        lines.append(
            f"- **{entity}** — mentioned {count} time{'s' if count != 1 else ''} {sigma_str}"
        )

    return "\n".join(lines)
