from __future__ import annotations
import hashlib


def compute_hash(title: str, content: str) -> str:
    text = (title + content).strip().lower()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def deduplicate(articles: list[dict]) -> list[dict]:
    if not articles:
        return []

    from intel.db import Article

    hashes = [a["content_hash"] for a in articles if "content_hash" in a]
    if not hashes:
        return articles

    existing = {
        row.content_hash
        for row in Article.select(Article.content_hash).where(
            Article.content_hash.in_(hashes)
        )
    }
    return [a for a in articles if a.get("content_hash") not in existing]
