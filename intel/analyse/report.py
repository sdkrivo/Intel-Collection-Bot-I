"""Deep structured situation report generator using claude-sonnet-4-6."""
from __future__ import annotations
import time

import anthropic

REPORT_SYSTEM_PROMPT = """You are a senior intelligence analyst writing a structured situation report.
Write for a reader who needs to make decisions, not a reader who wants background.
Lead with what changed, not what is. Flag uncertainty explicitly.
Use precise language. Avoid filler phrases. Maximum 800 words.
Structure your response with exactly these four Markdown sections:
## Situation summary
## Key developments
## Entities to watch
## Source quality note"""


def generate_report(
    articles: list[dict],
    watch_list,
    config: dict,
    budget=None,
    run=None,
) -> str:
    """Generate a structured deep report for one watch list using Sonnet."""
    api_key = config.get("anthropic_api_key", "")
    if not api_key:
        raise RuntimeError("anthropic_api_key is not set in config.yaml")

    model = config.get("report_model", "claude-sonnet-4-6")
    max_articles = config.get("max_articles_to_analyse", 30)
    articles = articles[:max_articles]

    lines = [f"Watch list: {watch_list.name}"]
    if getattr(watch_list, "description", None):
        lines.append(f"Context: {watch_list.description}")
    lines.append("")

    for i, art in enumerate(articles, 1):
        title = art.get("title", "")
        snippet = art.get("content", "")[:800]
        source = art.get("source_name", "Unknown")
        lines.append(f"{i}. [{source}] {title}\n{snippet}\n")

    user_message = "\n".join(lines)

    estimated = (budget.estimate(user_message) if budget else len(user_message) // 4) + 1000
    if budget and not budget.check(estimated):
        raise RuntimeError(f"Token budget exhausted — skipping report for '{watch_list.name}'.")

    client = anthropic.Anthropic(api_key=api_key)

    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=1500,
                system=REPORT_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_message}],
            )
            text = response.content[0].text.strip()
            total_tokens = response.usage.input_tokens + response.usage.output_tokens
            cost = budget.record(total_tokens, model) if budget else 0.0

            if run is not None:
                run.tokens_used = (run.tokens_used or 0) + total_tokens
                run.estimated_cost_usd = (run.estimated_cost_usd or 0.0) + cost
                run.save()

            return text
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(5)

    raise RuntimeError(f"Report generation failed after retry: {last_exc}") from last_exc
