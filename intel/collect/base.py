from __future__ import annotations
from abc import ABC, abstractmethod
from datetime import datetime


class BaseCollector(ABC):
    def __init__(self, config: dict) -> None:
        self.config = config
        self.errors: list[dict] = []

    @abstractmethod
    def collect(self, source) -> list[dict]:
        """Fetch articles from one source. Never raises — returns [] on any error."""

    def run_all(self, sources: list) -> int:
        """Collect from all sources, write new articles to DB. Returns insert count."""
        from intel.db import Article, _db
        from intel.process.dedup import compute_hash, deduplicate

        try:
            _db.connect(reuse_if_open=True)
        except Exception:
            pass

        total = 0
        for source in sources:
            try:
                raw = self.collect(source)
            except Exception as exc:
                self.errors.append(
                    {"source": getattr(source, "name", str(source)), "error": str(exc)}
                )
                continue

            for art in raw:
                art["content_hash"] = compute_hash(
                    art.get("title", ""), art.get("content", "")
                )

            new_articles = deduplicate(raw)

            for art in new_articles:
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
                        source_type=art.get("source_type", "rss"),
                        priority_flag=art.get("priority_flag", False),
                    )
                    total += 1
                except Exception:
                    pass  # IntegrityError on duplicate hash — skip silently

        return total
