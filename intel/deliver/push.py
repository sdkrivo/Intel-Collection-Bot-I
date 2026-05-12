from __future__ import annotations


def push_run_to_discord(run, bluf_sections: list[dict], config: dict) -> None:
    """Post run summary and per-watch-list BLUFs to a Discord channel via webhook."""
    webhook_url = config.get("discord_webhook_url", "")
    if not webhook_url:
        return

    import httpx

    date_str = (
        run.started_at.strftime("%Y-%m-%d %H:%M")
        if hasattr(run.started_at, "strftime")
        else str(run.started_at)[:16]
    )

    embeds = [
        {
            "title": f"Intel Run — {date_str} UTC",
            "description": (
                f"**Mode:** {run.mode}\n"
                f"**Collected:** {run.articles_collected} articles\n"
                f"**After filter:** {run.articles_filtered} relevant\n"
                f"**Tokens used:** {run.tokens_used:,}\n"
                f"**Est. cost:** ${run.estimated_cost_usd:.4f}"
            ),
            "color": 0x5865F2,
        }
    ]

    colors = [0x1F3A5F, 0x2E8B57, 0x8B0000, 0x4B0082, 0x006400, 0x8B4513]
    for i, section in enumerate(bluf_sections[:9]):  # Discord max 10 embeds
        count = section.get("article_count", 0)
        articles = section.get("articles", [])

        # Build sources field — up to 8 links, value must be ≤ 1024 chars
        source_lines: list[str] = []
        for art in articles[:8]:
            title = art.get("title", "Untitled")[:80]
            url = art.get("url", "")
            src = art.get("source_name", "")
            entry = f"[{title}]({url}) — {src}" if url else f"{title} — {src}"
            source_lines.append(entry)

        # Trim to fit Discord's 1024-char field value limit
        sources_value = ""
        for line in source_lines:
            candidate = sources_value + ("\n" if sources_value else "") + line
            if len(candidate) > 1024:
                break
            sources_value = candidate

        embed: dict = {
            "title": section["watch_list_name"],
            "description": section["bluf"][:4096],
            "color": colors[i % len(colors)],
            "footer": {
                "text": f"{count} article{'s' if count != 1 else ''} matched"
            },
        }
        if sources_value:
            embed["fields"] = [{"name": "📰 Sources", "value": sources_value, "inline": False}]
        embeds.append(embed)

    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(webhook_url, json={"embeds": embeds})
            r.raise_for_status()
    except Exception as exc:
        print(f"[Warning] Discord push failed: {exc}")


def push_telegram(message: str, config: dict) -> None:
    raise NotImplementedError("Telegram delivery implemented in Phase 4+.")


def push_slack(message: str, config: dict) -> None:
    raise NotImplementedError("Slack delivery implemented in Phase 4+.")
