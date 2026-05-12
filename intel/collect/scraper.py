"""Generic web scraper for OSINT outlets and news sites via BeautifulSoup4.

Source.url points to an index/listing page (e.g. bellingcat.com/news).
Source.notes may contain a JSON object with optional overrides:
  {"link_selector": "article a.post-link", "content_selector": "div.entry-content"}
"""
from __future__ import annotations
import json
import re
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from intel.collect.base import BaseCollector

# CSS selectors tried in order for finding article links on listing pages
_LINK_SELECTORS = [
    "article a",
    ".post a",
    ".entry a",
    ".story a",
    '[class*="article"] a',
    '[class*="post-title"] a',
    '[class*="entry-title"] a',
    "h2 a",
    "h3 a",
]

# CSS selectors tried in order for extracting article body text
_BODY_SELECTORS = [
    "article",
    '[class*="entry-content"]',
    '[class*="post-content"]',
    '[class*="article-body"]',
    "main",
    '[role="main"]',
    '[class*="content"]',
    "section",
]

# Meta properties checked for publication date
_DATE_PROPERTIES = (
    "article:published_time",
    "og:article:published_time",
    "pubdate",
    "date",
    "DC.date",
)


def _parse_meta_date(soup: BeautifulSoup) -> datetime | None:
    for meta in soup.find_all("meta"):
        prop = meta.get("property", "") or meta.get("name", "")
        if prop in _DATE_PROPERTIES:
            val = (meta.get("content") or "").strip()
            if val:
                try:
                    return datetime.fromisoformat(val[:19])
                except ValueError:
                    pass
    return None


class ScraperCollector(BaseCollector):
    """Scrapes OSINT outlets and general news/analysis sites."""

    def collect(self, source) -> list[dict]:
        lookback_hours = self.config.get("lookback_hours", 48)
        cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
        max_items = self.config.get("max_articles_per_source", 20)
        timeout = self.config.get("http_timeout", 20)

        custom_cfg: dict = {}
        if source.notes:
            try:
                custom_cfg = json.loads(source.notes)
            except (json.JSONDecodeError, TypeError):
                pass

        try:
            resp = httpx.get(source.url, timeout=timeout, follow_redirects=True)
            resp.raise_for_status()
        except Exception as exc:
            self.errors.append({"source": source.name, "error": str(exc)})
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        base_url = str(resp.url)
        source_domain = urlparse(base_url).netloc

        # ── Discover article links ───────────────────────────────────────────
        links: list[tuple[str, str]] = []
        seen_urls: set[str] = set()

        selectors = (
            [custom_cfg["link_selector"]] if "link_selector" in custom_cfg
            else _LINK_SELECTORS
        )

        for sel in selectors:
            for a in soup.select(sel):
                text = a.get_text(strip=True)
                href = a.get("href", "")
                if not href or not text or len(text) < 20:
                    continue
                full_url = urljoin(base_url, href)
                if urlparse(full_url).scheme not in ("http", "https"):
                    continue
                if urlparse(full_url).netloc != source_domain:
                    continue
                if full_url in seen_urls:
                    continue
                seen_urls.add(full_url)
                links.append((full_url, text))
            if links:
                break

        if not links:
            for a in soup.find_all("a", href=True):
                text = a.get_text(strip=True)
                if not text or len(text) < 20:
                    continue
                full_url = urljoin(base_url, a["href"])
                parsed = urlparse(full_url)
                if parsed.scheme not in ("http", "https"):
                    continue
                if parsed.netloc != source_domain:
                    continue
                if full_url in seen_urls:
                    continue
                seen_urls.add(full_url)
                links.append((full_url, text))

        # ── Fetch and extract each article ───────────────────────────────────
        results: list[dict] = []
        for url, anchor_text in links[:max_items * 2]:
            if len(results) >= max_items:
                break
            try:
                pr = httpx.get(url, timeout=timeout, follow_redirects=True)
                pr.raise_for_status()
                pr_soup = BeautifulSoup(pr.text, "lxml")

                pub_dt = _parse_meta_date(pr_soup)
                if pub_dt and pub_dt < cutoff:
                    continue

                body_sel = custom_cfg.get("content_selector")
                body = pr_soup.select_one(body_sel) if body_sel else None
                if body is None:
                    for sel in _BODY_SELECTORS:
                        body = pr_soup.select_one(sel)
                        if body:
                            break
                if body is None:
                    body = pr_soup.find("body") or pr_soup

                content = re.sub(r"\s+", " ", body.get_text(separator=" ", strip=True))[:5000]
                page_title = pr_soup.title.string.strip() if pr_soup.title else anchor_text

                results.append({
                    "title": page_title[:500],
                    "content": content,
                    "url": url,
                    "published_at": pub_dt,
                    "source_id": source.id,
                    "source_type": "scrape",
                    "priority_flag": False,
                })
            except Exception as exc:
                self.errors.append({
                    "source": f"{source.name}:{url[:60]}",
                    "error": str(exc),
                })

        return results
