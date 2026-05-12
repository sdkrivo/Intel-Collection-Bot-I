"""Web scraper collector. Implemented in Phase 4."""
from __future__ import annotations
from intel.collect.base import BaseCollector


class ScraperCollector(BaseCollector):
    def collect(self, source) -> list[dict]:
        raise NotImplementedError("Implemented in Phase 4.")
