from __future__ import annotations
import re
from datetime import datetime, timedelta

import feedparser

from intel.collect.base import BaseCollector

try:
    from bs4 import BeautifulSoup as _BS
    def _strip_html(html: str) -> str:
        return _BS(html, "lxml").get_text(separator=" ", strip=True) if html else ""
except ImportError:
    def _strip_html(html: str) -> str:
        return re.sub(r"<[^>]+>", " ", html).strip() if html else ""


def _struct_to_dt(struct) -> datetime | None:
    if struct is None:
        return None
    try:
        return datetime(*struct[:6])
    except Exception:
        return None


class RSSCollector(BaseCollector):
    def collect(self, source) -> list[dict]:
        try:
            feed = feedparser.parse(source.url)
        except Exception as exc:
            self.errors.append({"source": source.name, "error": str(exc)})
            return []

        lookback_hours = self.config.get("lookback_hours", 48)
        cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
        max_items = self.config.get("max_articles_per_source", 20)

        results: list[dict] = []
        for entry in feed.entries:
            pub_dt = _struct_to_dt(
                entry.get("published_parsed") or entry.get("updated_parsed")
            )
            if pub_dt and pub_dt < cutoff:
                continue

            raw_content = ""
            if entry.get("content"):
                raw_content = entry.content[0].get("value", "")
            elif entry.get("summary"):
                raw_content = entry.get("summary", "")

            content = _strip_html(raw_content) or _strip_html(entry.get("title", ""))
            title = _strip_html(entry.get("title", "Untitled"))

            results.append({
                "title": title,
                "content": content,
                "url": entry.get("link"),
                "published_at": pub_dt,
                "source_id": source.id,
                "source_type": "rss",
            })

            if len(results) >= max_items:
                break

        return results
