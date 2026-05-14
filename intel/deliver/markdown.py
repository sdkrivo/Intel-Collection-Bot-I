from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path

from intel import config as cfg


def write_report(
    run,
    bluf_sections: list[dict],
    articles: list[dict],
    *,
    trend_text: str = "",
    report_sections: dict | None = None,
) -> str:
    outputs_str = cfg.get("outputs_path", "outputs")
    outputs_dir = Path(outputs_str)
    if not outputs_dir.is_absolute():
        outputs_dir = cfg.PROJECT_ROOT / outputs_dir
    outputs_dir.mkdir(parents=True, exist_ok=True)

    date_str = datetime.utcnow().strftime("%Y-%m-%d")
    if run.mode == "topic" and run.topic:
        filename = f"{date_str}_topic_{run.topic.replace(' ', '_')}.md"
    else:
        filename = f"{date_str}_full.md"

    output_path = outputs_dir / filename

    lines: list[str] = [
        f"# Intel Run — {date_str}",
        f"**Mode:** {run.mode}{f': {run.topic}' if run.topic else ''}",
        (
            f"**Sources checked:** {run.articles_collected}  |  "
            f"**Articles after filter:** {run.articles_filtered}  |  "
            f"**Tokens used:** {run.tokens_used:,}"
        ),
        "",
        "---",
        "",
    ]

    if trend_text:
        lines += [trend_text, "", "---", ""]

    # Group articles by watch list ID for the sources section
    wl_article_map: dict[int, list[dict]] = {}
    for art in articles:
        wl_ids: list[int] = json.loads(art.get("watch_list_ids") or "[]")
        for wl_id in wl_ids:
            wl_article_map.setdefault(wl_id, []).append(art)

    for section in bluf_sections:
        wl_name = section["watch_list_name"]
        wl_id = section.get("watch_list_id")
        bluf = section["bluf"]
        count = section.get("article_count", 0)

        lines += [
            f"## {wl_name}",
            f"*{count} article{'s' if count != 1 else ''} matched*",
            "",
            bluf,
            "",
        ]

        if report_sections and wl_id in report_sections:
            lines += [report_sections[wl_id], ""]

        lines += ["### Sources"]

        for art in wl_article_map.get(wl_id, [])[:20]:
            title = art.get("title", "Untitled")
            url = art.get("url", "")
            source_name = art.get("source_name", "")
            pub = art.get("published_at")
            pub_str = pub.strftime("%Y-%m-%d %H:%M") if hasattr(pub, "strftime") else str(pub or "")
            link = f"[{title}]({url})" if url else title
            meta_parts = [p for p in [source_name, pub_str] if p]
            meta = " — ".join(meta_parts)
            lines.append(f"- {link}{' — ' + meta if meta else ''}")

        lines += ["", "---", ""]

    output_path.write_text("\n".join(lines), encoding="utf-8")
    return str(output_path)
