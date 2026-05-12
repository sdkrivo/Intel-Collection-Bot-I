"""Personal relevance ranker: watch list weights, priority boost, feedback history."""
from __future__ import annotations
import json


def rank_articles(
    articles: list[dict],
    watch_lists: list,
    feedback_history: list,
) -> list[dict]:
    """Reorder articles by final_score = (relevance * wl_weight) + priority_boost + feedback_boost."""
    wl_weights: dict[int, float] = {wl.id: wl.weight for wl in watch_lists}

    # Compute per-watch-list feedback boost from history (requires ≥3 ratings)
    wl_ratings: dict[int, list[int]] = {}
    for fb in feedback_history:
        wl_id = getattr(fb, "watch_list_id", None)
        if wl_id:
            wl_ratings.setdefault(wl_id, []).append(fb.rating)

    wl_feedback_boost: dict[int, float] = {}
    for wl_id, ratings in wl_ratings.items():
        if len(ratings) >= 3:
            mean = sum(ratings) / len(ratings)
            # Each rating point above/below neutral (3) → ±0.05
            wl_feedback_boost[wl_id] = (mean - 3.0) * 0.05

    for art in articles:
        base = art.get("relevance_score", 0.0)
        wl_ids: list[int] = json.loads(art.get("watch_list_ids") or "[]")

        max_weight = max((wl_weights.get(wl_id, 1.0) for wl_id in wl_ids), default=1.0)
        score = base * max_weight

        if art.get("priority_flag"):
            score += 0.2

        boosts = [wl_feedback_boost[wl_id] for wl_id in wl_ids if wl_id in wl_feedback_boost]
        if boosts:
            score += sum(boosts) / len(boosts)

        art["final_score"] = round(min(max(score, 0.0), 1.5), 4)

    return sorted(articles, key=lambda a: a.get("final_score", 0.0), reverse=True)
