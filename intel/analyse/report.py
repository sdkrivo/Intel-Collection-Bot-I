"""Deep structured situation report generator. Implemented in Phase 6."""
from __future__ import annotations

REPORT_SYSTEM_PROMPT = """
You are a senior intelligence analyst writing a structured situation report.
Write for a reader who needs to make decisions, not a reader who wants background.
Lead with what changed, not what is. Flag uncertainty explicitly.
Use precise language. Avoid filler phrases. Maximum 800 words.
"""


def generate_report(articles: list[dict], watch_list, config: dict) -> str:
    raise NotImplementedError("Implemented in Phase 6.")
