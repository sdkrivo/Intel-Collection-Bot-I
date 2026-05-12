from __future__ import annotations
import json


def keyword_score(article: dict, watch_lists: list) -> tuple[float, list[int]]:
    """Return (score 0-1, matched_watch_list_ids). Case-insensitive partial match."""
    text = (article.get("title", "") + " " + article.get("content", "")).lower()

    total_keywords = 0
    matched = 0
    matched_ids: list[int] = []

    for wl in watch_lists:
        if not getattr(wl, "active", True):
            continue
        keywords: list[str] = json.loads(wl.keywords) if wl.keywords else []
        wl_matched = False
        for kw in keywords:
            total_keywords += 1
            if kw.lower() in text:
                matched += 1
                wl_matched = True
        if wl_matched:
            matched_ids.append(wl.id)

    score = matched / total_keywords if total_keywords > 0 else 0.0
    return score, matched_ids


def filter_articles(articles: list[dict], threshold: float = 0.1) -> list[dict]:
    """Score every article against active watch lists; return those above threshold."""
    from intel.db import WatchList

    watch_lists = list(WatchList.select().where(WatchList.active == True))  # noqa: E712
    if not watch_lists:
        return []

    scored: list[dict] = []
    for art in articles:
        score, wl_ids = keyword_score(art, watch_lists)
        art["relevance_score"] = score
        art["watch_list_ids"] = json.dumps(wl_ids)
        if score >= threshold:
            scored.append(art)

    return sorted(scored, key=lambda a: a.get("relevance_score", 0.0), reverse=True)
