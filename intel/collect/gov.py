"""Government portal press release collector."""
from __future__ import annotations
import re
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from intel.collect.base import BaseCollector

_DATE_PATTERNS = [
    (r'\b([A-Z][a-z]+ \d{1,2},\s*\d{4})\b', "%B %d, %Y"),
    (r'\b([A-Z][a-z]+ \d{1,2} \d{4})\b', "%B %d %Y"),
    (r'\b(\d{1,2}/\d{1,2}/\d{4})\b', "%m/%d/%Y"),
    (r'\b(\d{4}-\d{2}-\d{2})\b', "%Y-%m-%d"),
]


def _parse_date_text(text: str) -> datetime | None:
    for pattern, fmt in _DATE_PATTERNS:
        m = re.search(pattern, text)
        if m:
            raw = m.group(1).strip()
            for f in [fmt, fmt.replace(",", "")]:
                try:
                    return datetime.strptime(raw, f)
                except ValueError:
                    continue
    return None


class GovCollector(BaseCollector):
    """Scrapes government press release listing pages."""

    def collect(self, source) -> list[dict]:
        lookback_hours = self.config.get("lookback_hours", 48)
        cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
        max_items = self.config.get("max_articles_per_source", 20)
        timeout = self.config.get("http_timeout", 20)

        try:
            resp = httpx.get(source.url, timeout=timeout, follow_redirects=True)
            resp.raise_for_status()
        except Exception as exc:
            self.errors.append({"source": source.name, "error": str(exc)})
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        base_url = str(resp.url)

        # Collect candidate links with anchor text and surrounding context
        candidates: list[tuple[str, str, str]] = []
        for a in soup.find_all("a", href=True):
            text = a.get_text(strip=True)
            if not text or len(text) < 15:
                continue
            parent = a.parent
            context = parent.get_text(" ", strip=True) if parent else text
            full_url = urljoin(base_url, a["href"])
            parsed = urlparse(full_url)
            if parsed.scheme not in ("http", "https"):
                continue
            candidates.append((full_url, text, context))

        results: list[dict] = []
        seen: set[str] = set()

        for url, title, context in candidates:
            if len(results) >= max_items:
                break
            if url in seen:
                continue
            seen.add(url)

            # Skip if date detected and article is too old
            pub_dt = _parse_date_text(context)
            if pub_dt and pub_dt < cutoff:
                continue

            # Fetch the press release page
            try:
                pr = httpx.get(url, timeout=timeout, follow_redirects=True)
                pr.raise_for_status()
                pr_soup = BeautifulSoup(pr.text, "lxml")

                body = None
                for sel in ["article", "main", '[class*="content"]', '[class*="body"]', "section"]:
                    body = pr_soup.select_one(sel)
                    if body:
                        break
                if body is None:
                    body = pr_soup.find("body") or pr_soup

                content = body.get_text(separator=" ", strip=True)[:5000]
                page_title = pr_soup.title.string.strip() if pr_soup.title else title

            except Exception as exc:
                self.errors.append({"source": f"{source.name}:{url[:60]}", "error": str(exc)})
                continue

            results.append({
                "title": page_title[:500],
                "content": content,
                "url": url,
                "published_at": pub_dt,
                "source_id": source.id,
                "source_type": "gov",
                "priority_flag": True,
            })

        return results
