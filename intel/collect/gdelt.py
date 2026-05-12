"""GDELT DOC 2.0 API collector. No API key required."""
from __future__ import annotations
import json
from datetime import datetime

import httpx

GDELT_API = "https://api.gdeltproject.org/api/v2/doc/doc"


class GDELTCollector:
    """Queries GDELT for articles matching each active watch list."""

    def __init__(self, config: dict) -> None:
        self.config = config
        self.errors: list[dict] = []

    def collect(self, watch_list) -> list[dict]:
        try:
            kw_list = json.loads(watch_list.keywords) if watch_list.keywords else []
        except (json.JSONDecodeError, TypeError):
            kw_list = []
        if not kw_list:
            return []

        query = " OR ".join(kw_list[:5])
        lookback_hours = self.config.get("lookback_hours", 48)
        max_items = self.config.get("max_articles_per_source", 20)
        timeout = self.config.get("http_timeout", 20)

        try:
            resp = httpx.get(
                GDELT_API,
                params={
                    "query": query,
                    "mode": "artlist",
                    "maxrecords": str(max_items),
                    "format": "json",
                    "timespan": f"{int(lookback_hours)}H",
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            self.errors.append({"source": f"GDELT:{watch_list.name}", "error": str(exc)})
            return []

        articles = data.get("articles") or []
        results: list[dict] = []
        for item in articles[:max_items]:
            pub_dt: datetime | None = None
            seen_date = item.get("seendate", "")
            if seen_date:
                try:
                    pub_dt = datetime.strptime(seen_date, "%Y%m%dT%H%M%SZ")
                except ValueError:
                    pass

            domain = item.get("domain", "")
            title = item.get("title", "Untitled")
            results.append({
                "title": title,
                "content": f"[Source: {domain}] {title}",
                "url": item.get("url", ""),
                "published_at": pub_dt,
                "source_id": None,
                "source_type": "api",
                "priority_flag": False,
            })
        return results

    def run_all(self, watch_lists: list) -> int:
        from intel.db import Article, _db
        from intel.process.dedup import compute_hash, deduplicate

        try:
            _db.connect(reuse_if_open=True)
        except Exception:
            pass

        all_raw: list[dict] = []
        for wl in watch_lists:
            try:
                all_raw.extend(self.collect(wl))
            except Exception as exc:
                self.errors.append({"source": f"GDELT:{wl.name}", "error": str(exc)})

        for art in all_raw:
            art["content_hash"] = compute_hash(art.get("title", ""), art.get("content", ""))

        total = 0
        for art in deduplicate(all_raw):
            try:
                Article.create(
                    source_id=art.get("source_id"),
                    account_id=art.get("account_id"),
                    url=art.get("url"),
                    title=art.get("title", ""),
                    content=art.get("content", ""),
                    published_at=art.get("published_at"),
                    fetched_at=datetime.utcnow(),
                    content_hash=art["content_hash"],
                    source_type=art.get("source_type", "api"),
                    priority_flag=art.get("priority_flag", False),
                )
                total += 1
            except Exception:
                pass
        return total
