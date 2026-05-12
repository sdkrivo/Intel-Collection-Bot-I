"""X/Twitter collector via Nitter RSS proxy."""
from __future__ import annotations
import re
from datetime import datetime, timedelta

import feedparser
import httpx

from intel.collect.base import BaseCollector


def _struct_to_dt(struct) -> datetime | None:
    if struct is None:
        return None
    try:
        return datetime(*struct[:6])
    except Exception:
        return None


class NitterCollector(BaseCollector):
    """Reads X/Twitter accounts via public Nitter RSS instances."""

    def _find_instance(self) -> str | None:
        instances = self.config.get("nitter_instances", [
            "https://nitter.net",
            "https://nitter.privacydev.net",
            "https://nitter.poast.org",
        ])
        timeout = self.config.get("http_timeout", 10)
        for instance in instances:
            try:
                resp = httpx.get(instance, timeout=timeout, follow_redirects=True)
                if resp.status_code == 200:
                    print(f"[NitterCollector] Using: {instance}")
                    return instance
            except Exception:
                continue
        return None

    def collect(self, account) -> list[dict]:
        instance = self._find_instance()
        if not instance:
            self.errors.append({"source": account.handle, "error": "No Nitter instance available"})
            return []

        handle = account.handle.lstrip("@")
        rss_url = f"{instance}/{handle}/rss"

        lookback_hours = self.config.get("lookback_hours", 48)
        cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
        max_items = self.config.get("max_articles_per_source", 20)

        try:
            feed = feedparser.parse(rss_url)
        except Exception as exc:
            self.errors.append({"source": account.handle, "error": str(exc)})
            return []

        results: list[dict] = []
        for entry in feed.entries:
            pub_dt = _struct_to_dt(
                entry.get("published_parsed") or entry.get("updated_parsed")
            )
            if pub_dt and pub_dt < cutoff:
                continue

            title = entry.get("title", "")[:200]
            content = re.sub(r"<[^>]+>", " ", entry.get("summary", "") or title).strip()

            results.append({
                "title": title,
                "content": content,
                "url": entry.get("link"),
                "published_at": pub_dt,
                "account_id": account.id,
                "source_type": "social",
                "priority_flag": account.priority == 1,
            })
            if len(results) >= max_items:
                break

        return results
