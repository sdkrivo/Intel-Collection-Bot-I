from __future__ import annotations
import time

import anthropic

BLUF_SYSTEM_PROMPT = """You are an intelligence analyst producing Bottom Line Up Front (BLUF) summaries.
A BLUF states the single most important conclusion first, followed by 2-3 supporting
points. It is written for a reader who will act on it. Be specific, not generic.
Do not hedge. Do not repeat the question. Maximum 150 words.
After each factual claim, cite the source publication in square brackets, e.g. [BBC World].
Use the source names provided with each article."""


class TokenBudget:
    def __init__(self, max_tokens: int) -> None:
        self.max_tokens = max_tokens
        self.used = 0
        self.cost_usd = 0.0

    def estimate(self, text: str) -> int:
        return len(text) // 4

    def check(self, estimated: int) -> bool:
        return (self.used + estimated) <= self.max_tokens

    def record(self, actual_tokens: int, model: str) -> float:
        self.used += actual_tokens
        rates = {
            "claude-haiku-4-5-20251001": 0.00025 / 1000,
            "claude-sonnet-4-6": 0.003 / 1000,
        }
        cost = actual_tokens * rates.get(model, 0.001 / 1000)
        self.cost_usd += cost
        return cost


def generate_bluf(
    articles: list[dict],
    watch_list_name: str,
    config: dict,
    budget: TokenBudget | None = None,
    run=None,
) -> str:
    api_key = config.get("anthropic_api_key", "")
    if not api_key:
        raise RuntimeError("anthropic_api_key is not set in config.yaml")

    model = config.get("bluf_model", "claude-haiku-4-5-20251001")
    max_articles = config.get("max_articles_to_analyse", 30)
    articles = articles[:max_articles]

    lines = [f"Topic: {watch_list_name}\n"]
    for i, art in enumerate(articles, 1):
        title = art.get("title", "")
        snippet = art.get("content", "")[:500]
        source_name = art.get("source_name", "Unknown")
        lines.append(f"{i}. [{source_name}] {title}\n{snippet}\n")
    user_message = "\n".join(lines)

    estimated = (budget.estimate(user_message) if budget else len(user_message) // 4) + 250
    if budget and not budget.check(estimated):
        raise RuntimeError(
            f"Token budget exhausted — skipping BLUF for '{watch_list_name}'."
        )

    client = anthropic.Anthropic(api_key=api_key)

    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=300,
                system=BLUF_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_message}],
            )
            bluf_text = response.content[0].text.strip()
            total_tokens = response.usage.input_tokens + response.usage.output_tokens
            cost = budget.record(total_tokens, model) if budget else 0.0

            if run is not None:
                run.tokens_used = (run.tokens_used or 0) + total_tokens
                run.estimated_cost_usd = (run.estimated_cost_usd or 0.0) + cost
                run.save()

            return bluf_text
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(5)

    raise RuntimeError(f"BLUF generation failed after retry: {last_exc}") from last_exc
