from __future__ import annotations
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import typer

from intel import config as cfg
from intel.db import (
    init_db,
    Source,
    Account,
    WatchList,
    Article,
    Run,
    Feedback,
)

app = typer.Typer(
    name="intel",
    help="INTEL — Geopolitical Intelligence Apparatus",
    no_args_is_help=True,
)
manage_app = typer.Typer(
    help="Manage sources, accounts, and watch lists",
    no_args_is_help=True,
)
app.add_typer(manage_app, name="manage")


def _require_config() -> dict:
    """Load config, printing a clean error and exiting on failure."""
    try:
        return cfg.load_config()
    except FileNotFoundError as exc:
        typer.echo(f"[Error] {exc}")
        raise typer.Exit(code=1)
    except ValueError as exc:
        typer.echo(f"[Error] {exc}")
        raise typer.Exit(code=1)


def _resolve_path(config: dict, key: str, default: str) -> str:
    """Return an absolute path from config, resolving relative paths against PROJECT_ROOT."""
    p = Path(config.get(key, default))
    return str(p if p.is_absolute() else cfg.PROJECT_ROOT / p)


def _open_db(config: dict) -> None:
    """Initialise (or re-initialise) the database for the current command."""
    init_db(_resolve_path(config, "db_path", "data/intel.db"))


# ── Run command ───────────────────────────────────────────────────────────────

@app.command()
def run(
    full: bool = typer.Option(False, "--full", help="Run full analysis across all active watch lists"),
    topic: Optional[str] = typer.Option(None, "--topic", help="Run analysis for a single watch list by name"),
    depth: str = typer.Option("quick", "--depth", help="Analysis depth: quick (BLUFs only) or deep (BLUFs + reports)"),
) -> None:
    """Collect, filter, and analyse intelligence. Use --full or --topic NAME."""
    if not full and not topic:
        typer.echo("[Error] Specify --full or --topic NAME.")
        raise typer.Exit(code=1)

    config = _require_config()

    if not config.get("anthropic_api_key"):
        typer.echo("[Error] anthropic_api_key is not set in config.yaml. Add it before running analysis.")
        raise typer.Exit(code=1)

    _open_db(config)

    from intel.process.filter import filter_articles
    from intel.analyse.bluf import generate_bluf, TokenBudget
    from intel.deliver.markdown import write_report
    from intel.deliver.runlog import log_run
    from intel.deliver.push import push_run_to_discord

    mode = "topic" if topic else "full"
    run_record = Run.create(
        mode=mode,
        topic=topic,
        started_at=datetime.utcnow(),
        status="running",
    )

    try:
        # ── Collect from all source types in parallel ──────────────────────
        from intel.collect.rss import RSSCollector
        from intel.collect.gov import GovCollector
        from intel.collect.gdelt import GDELTCollector
        from intel.collect.twitter_nitter import NitterCollector
        from intel.collect.telegram import TelegramCollector
        from intel.collect.docs import DocCollector
        from intel.collect.scraper import ScraperCollector
        from concurrent.futures import ThreadPoolExecutor, wait as futures_wait, FIRST_COMPLETED

        active_sources = list(Source.select().where(Source.active == True))  # noqa: E712
        active_accounts = list(Account.select().where(Account.active == True))  # noqa: E712
        active_wls_for_collect = list(WatchList.select().where(WatchList.active == True))  # noqa: E712

        collectors_and_args: list[tuple] = [
            (RSSCollector(config), [s for s in active_sources if s.type == "rss"]),
            (GovCollector(config), [s for s in active_sources if s.type == "gov"]),
            (ScraperCollector(config), [s for s in active_sources if s.type == "scrape"]),
            (DocCollector(config), [s for s in active_sources if s.type == "doc"]),
            (GDELTCollector(config), active_wls_for_collect),
            (NitterCollector(config), [a for a in active_accounts if a.platform == "twitter"]),
            (TelegramCollector(config), [a for a in active_accounts if a.platform == "telegram"]),
        ]
        collectors_and_args = [(c, args) for c, args in collectors_and_args if args]

        typer.echo(f"Running {len(collectors_and_args)} collector(s) in parallel...")
        all_collector_instances: list = [c for c, _ in collectors_and_args]
        total_collected = 0

        _COLLECTOR_TIMEOUT = 120  # seconds; prevents a hung collector from stalling the run
        ex = ThreadPoolExecutor(max_workers=4)
        futures = {ex.submit(c.run_all, args): c for c, args in collectors_and_args}
        done, pending = futures_wait(futures, timeout=_COLLECTOR_TIMEOUT)
        for future in done:
            coll = futures[future]
            try:
                count = future.result()
                total_collected += count
                typer.echo(f"  {type(coll).__name__}: {count} new article(s)")
            except Exception as exc:
                typer.echo(f"  [Warning] {type(coll).__name__} failed: {exc}")
        for future in pending:
            coll = futures[future]
            typer.echo(f"  [Warning] {type(coll).__name__} timed out after {_COLLECTOR_TIMEOUT}s")
        ex.shutdown(wait=False)

        run_record.articles_collected = total_collected
        all_errors: list[dict] = []
        for c in all_collector_instances:
            all_errors.extend(getattr(c, "errors", []))
        if all_errors:
            run_record.errors = json.dumps(all_errors)
        run_record.save()
        typer.echo(f"  Total: {total_collected} new article(s) added to DB.")

        # ── Build article dicts from recent DB records ─────────────────────
        lookback = timedelta(hours=config.get("lookback_hours", 48))
        cutoff = datetime.utcnow() - lookback
        source_map = {s.id: s.name for s in Source.select()}

        recent = list(Article.select().where(Article.fetched_at >= cutoff))
        article_dicts = [
            {
                "id": art.id,
                "title": art.title,
                "content": art.content,
                "url": art.url,
                "published_at": art.published_at,
                "source_type": art.source_type,
                "priority_flag": art.priority_flag,
                "content_hash": art.content_hash,
                "source_name": source_map.get(art.source_id, "Unknown"),
                "source_id": art.source_id,
            }
            for art in recent
        ]

        # ── Filter ────────────────────────────────────────────────────────
        typer.echo(f"Filtering {len(article_dicts)} article(s) in window...")
        filtered = filter_articles(article_dicts)
        run_record.articles_filtered = len(filtered)
        run_record.save()
        typer.echo(f"  {len(filtered)} article(s) passed relevance filter.")

        # ── NER ───────────────────────────────────────────────────────────
        from intel.process.ner import run_ner_on_articles
        try:
            filtered_ids = [a["id"] for a in filtered if a.get("id")]
            if filtered_ids:
                filtered_db_arts = list(Article.select().where(Article.id << filtered_ids))
                run_ner_on_articles(filtered_db_arts)
                typer.echo(f"  NER complete on {len(filtered_db_arts)} article(s).")
        except RuntimeError as exc:
            typer.echo(f"  [Warning] NER skipped: {exc}")

        # ── Rank ──────────────────────────────────────────────────────────
        from intel.process.ranker import rank_articles
        all_active_wls = list(WatchList.select().where(WatchList.active == True))  # noqa: E712
        feedback_history = list(Feedback.select())
        filtered = rank_articles(filtered, all_active_wls, feedback_history)

        # ── Determine watch lists for this run ─────────────────────────────
        active_wls = list(WatchList.select().where(WatchList.active == True))  # noqa: E712
        if topic:
            active_wls = [wl for wl in active_wls if wl.name.lower() == topic.lower()]
            if not active_wls:
                typer.echo(f"[Error] No active watch list named '{topic}'.")
                raise typer.Exit(code=1)

        # ── Generate BLUFs ────────────────────────────────────────────────
        budget = TokenBudget(config.get("max_tokens_per_run", 50000))
        bluf_sections: list[dict] = []

        for wl in active_wls:
            wl_arts = [
                a for a in filtered
                if wl.id in json.loads(a.get("watch_list_ids") or "[]")
            ]
            if not wl_arts:
                continue

            typer.echo(f"Generating BLUF for '{wl.name}' ({len(wl_arts)} articles)...")
            try:
                bluf = generate_bluf(wl_arts, wl.name, config, budget=budget, run=run_record)
                bluf_sections.append({
                    "watch_list_name": wl.name,
                    "watch_list_id": wl.id,
                    "bluf": bluf,
                    "article_count": len(wl_arts),
                    "articles": wl_arts,
                })
            except RuntimeError as exc:
                typer.echo(f"  [Warning] {exc}")
                existing = json.loads(run_record.errors or "[]")
                run_record.errors = json.dumps(existing + [str(exc)])
                run_record.save()

        # ── ChromaDB indexing ─────────────────────────────────────────────
        from intel.analyse.rag import index_articles
        try:
            n_indexed = index_articles(filtered, config)
            if n_indexed:
                typer.echo(f"  ChromaDB: {n_indexed} article(s) indexed.")
        except Exception as exc:
            typer.echo(f"  [Warning] ChromaDB indexing skipped: {exc}")

        # ── Deep reports (--depth deep) ───────────────────────────────────
        report_sections: dict[int, str] = {}
        if depth == "deep":
            from intel.analyse.report import generate_report
            for section in bluf_sections:
                wl_id = section.get("watch_list_id")
                wl = next((w for w in active_wls if w.id == wl_id), None)
                if wl is None:
                    continue
                wl_arts = section.get("articles", [])
                typer.echo(f"Generating deep report for '{wl.name}'...")
                try:
                    report_text = generate_report(
                        wl_arts, wl, config, budget=budget, run=run_record
                    )
                    report_sections[wl_id] = report_text
                except RuntimeError as exc:
                    typer.echo(f"  [Warning] Report skipped: {exc}")

        # ── Trend analysis ────────────────────────────────────────────────
        trend_text = ""
        try:
            from intel.analyse.trends import compute_entity_frequency, detect_anomalies, trend_summary
            freq = compute_entity_frequency(days=7)
            anomalies = detect_anomalies(freq)
            trend_text = trend_summary(anomalies)
        except Exception:
            pass

        # ── Write output ──────────────────────────────────────────────────
        output_path = write_report(
            run_record,
            bluf_sections,
            filtered,
            trend_text=trend_text,
            report_sections=report_sections,
        )
        run_record.output_path = output_path
        run_record.finished_at = datetime.utcnow()
        run_record.status = "done"
        run_record.save()

        log_run(run_record)
        push_run_to_discord(run_record, bluf_sections, config)

        typer.echo(f"\nRun complete.")
        typer.echo(f"Output:   {output_path}")
        typer.echo(f"Articles: {run_record.articles_collected} collected / {run_record.articles_filtered} filtered")
        typer.echo(f"Tokens:   {run_record.tokens_used:,} | Est. cost: ${run_record.estimated_cost_usd:.4f}")
        if all_errors:
            typer.echo(f"Errors:   {len(all_errors)} source(s) failed (see runs.log)")

    except typer.Exit:
        raise
    except Exception as exc:
        run_record.status = "failed"
        run_record.finished_at = datetime.utcnow()
        existing = json.loads(run_record.errors or "[]")
        run_record.errors = json.dumps(existing + [str(exc)])
        run_record.save()
        try:
            log_run(run_record)
        except Exception:
            pass
        typer.echo(f"[Error] Run failed: {exc}")
        raise typer.Exit(code=1)


# ── Query command ─────────────────────────────────────────────────────────────

@app.command()
def query(
    question: str = typer.Argument(..., help="Question to answer from the article archive"),
) -> None:
    """Run a RAG query against stored articles and print a cited answer."""
    config = _require_config()
    _open_db(config)
    from intel.analyse.rag import query_archive
    try:
        answer = query_archive(question, config)
        typer.echo(answer)
    except RuntimeError as exc:
        typer.echo(f"[Error] {exc}")
        raise typer.Exit(code=1)


# ── Feedback command ──────────────────────────────────────────────────────────

@app.command()
def feedback(
    article_id: int = typer.Argument(..., help="ID of the article to rate"),
    rating: int = typer.Argument(..., help="Rating from 1 (not useful) to 5 (very useful)"),
) -> None:
    """Record relevance feedback for an article to improve future ranking."""
    config = _require_config()
    _open_db(config)

    if rating < 1 or rating > 5:
        typer.echo("[Error] Rating must be between 1 and 5.")
        raise typer.Exit(code=1)

    try:
        article = Article.get_by_id(article_id)
    except Article.DoesNotExist:
        typer.echo(f"[Error] Article {article_id} not found.")
        raise typer.Exit(code=1)

    wl_ids = json.loads(article.watch_list_ids or "[]")
    watch_list = None
    if wl_ids:
        try:
            watch_list = WatchList.get_by_id(wl_ids[0])
        except WatchList.DoesNotExist:
            pass

    Feedback.create(
        article=article,
        rating=rating,
        watch_list=watch_list,
        created_at=datetime.utcnow(),
    )
    typer.echo(f"Feedback recorded: article {article_id} rated {rating}/5.")


# ── Status command ────────────────────────────────────────────────────────────

@app.command()
def status() -> None:
    """Print system status: config, database, models, last run."""
    from pathlib import Path
    from intel import config as cfg

    # ── Config ────────────────────────────────────────────────────────────
    config: dict = {}
    config_ok = False
    try:
        config = cfg.load_config()
        config_ok = True
        config_status = "FOUND"
    except FileNotFoundError:
        config_status = "MISSING"
    except ValueError as exc:
        first_line = str(exc).splitlines()[0]
        config_status = f"INVALID — {first_line}"

    api_key_status = "SET" if config.get("anthropic_api_key") else "MISSING"

    # ── Database ──────────────────────────────────────────────────────────
    db_status = "NOT INITIALISED"
    n_sources = n_watchlists = n_accounts = 0
    last_run_line = "no runs yet"
    if config_ok:
        try:
            db_path = Path(config.get("db_path", "data/intel.db"))
            if not db_path.is_absolute():
                db_path = cfg.PROJECT_ROOT / db_path
            if db_path.exists():
                from intel.db import init_db, Article, Source, WatchList, Account, Run
                init_db(str(db_path))
                n_articles = Article.select().count()
                n_sources = Source.select().where(Source.active == True).count()  # noqa: E712
                n_watchlists = WatchList.select().where(WatchList.active == True).count()  # noqa: E712
                n_accounts = Account.select().where(Account.active == True).count()  # noqa: E712
                last_run = Run.select().order_by(Run.started_at.desc()).first()
                last_run_str = (
                    str(last_run.started_at)[:10]
                    if last_run and last_run.started_at
                    else "never"
                )
                db_status = f"FOUND ({n_articles:,} articles, last run: {last_run_str})"
                if last_run:
                    last_run_line = (
                        f"{str(last_run.finished_at or last_run.started_at)[:16]} — "
                        f"{last_run.articles_filtered} articles — "
                        f"{(last_run.tokens_used or 0):,} tokens — "
                        f"${last_run.estimated_cost_usd or 0.0:.4f}"
                    )
        except Exception as exc:
            db_status = f"ERROR — {exc}"

    # ── ChromaDB ──────────────────────────────────────────────────────────
    chroma_status = "NOT INITIALISED"
    if config_ok:
        try:
            chroma_path = Path(config.get("chromadb_path", "data/chromadb"))
            if not chroma_path.is_absolute():
                chroma_path = cfg.PROJECT_ROOT / chroma_path
            chroma_status = "FOUND" if chroma_path.exists() else "NOT INITIALISED"
        except Exception:
            pass

    # ── Telegram session ──────────────────────────────────────────────────
    session_path = cfg.PROJECT_ROOT / "data" / "telegram.session"
    telegram_status = "FOUND" if session_path.exists() else "NOT SET UP"

    # ── spaCy model ───────────────────────────────────────────────────────
    spacy_model = config.get("spacy_model", "en_core_web_sm") if config_ok else "en_core_web_sm"
    try:
        import spacy as _spacy
        _spacy.load(spacy_model)
        spacy_status = "INSTALLED"
    except Exception:
        spacy_status = f"MISSING (run: python -m spacy download {spacy_model})"

    # ── Print table ───────────────────────────────────────────────────────
    W = 22

    def _row(label: str, value: str) -> str:
        return f"  {(label + ':'):<{W}} {value}"

    typer.echo("")
    typer.echo("  INTEL — System Status")
    typer.echo("  " + "─" * 54)
    typer.echo(_row("Config file", config_status))
    typer.echo(_row("Anthropic API key", api_key_status))
    typer.echo(_row("Database", db_status))
    typer.echo(_row("ChromaDB", chroma_status))
    typer.echo(_row("Telegram session", telegram_status))
    typer.echo(_row("spaCy model", spacy_status))
    typer.echo("  " + "─" * 54)
    typer.echo(_row("Sources (active)", str(n_sources)))
    typer.echo(_row("Watch lists (active)", str(n_watchlists)))
    typer.echo(_row("Accounts (active)", str(n_accounts)))
    typer.echo("  " + "─" * 54)
    typer.echo(_row("Last run", last_run_line))
    typer.echo("")


# ── Manage subcommands ────────────────────────────────────────────────────────

@manage_app.command("init")
def manage_init() -> None:
    """Create the SQLite database and all tables. Safe to run multiple times."""
    config = _require_config()
    db_path = _resolve_path(config, "db_path", "data/intel.db")
    init_db(db_path)
    typer.echo(f"Database initialised at {db_path}.")


@manage_app.command("add-source")
def manage_add_source(
    name: str = typer.Option(..., "--name", prompt="Source name"),
    url: str = typer.Option(..., "--url", prompt="URL"),
    source_type: str = typer.Option(..., "--type", prompt="Type (rss/scrape/api/gov/doc)"),
    credibility: float = typer.Option(0.7, "--credibility", help="Credibility score 0.0-1.0"),
    notes: Optional[str] = typer.Option(None, "--notes", help="Optional notes"),
) -> None:
    """Interactively add a new RSS, scrape, API, or government source."""
    config = _require_config()
    _open_db(config)
    source = Source.create(
        name=name,
        url=url,
        type=source_type,
        credibility=credibility,
        notes=notes,
        created_at=datetime.utcnow(),
    )
    typer.echo(f"Source '{source.name}' added (ID {source.id}).")


@manage_app.command("add-account")
def manage_add_account(
    platform: str = typer.Option(..., "--platform", prompt="Platform (telegram/twitter/gov_portal)"),
    handle: str = typer.Option(..., "--handle", prompt="Handle/username"),
    display_name: str = typer.Option(..., "--display-name", prompt="Display name"),
    priority: int = typer.Option(2, "--priority", help="Priority: 1=always, 2=normal, 3=low"),
    notes: Optional[str] = typer.Option(None, "--notes", help="Optional notes"),
) -> None:
    """Interactively add a Telegram, Twitter, or government portal account."""
    config = _require_config()
    _open_db(config)
    account = Account.create(
        platform=platform,
        handle=handle,
        display_name=display_name,
        priority=priority,
        notes=notes,
        created_at=datetime.utcnow(),
    )
    typer.echo(f"Account '{account.display_name}' added (ID {account.id}).")


@manage_app.command("add-watchlist")
def manage_add_watchlist(
    name: str = typer.Option(..., "--name", prompt="Watch list name"),
    keywords: str = typer.Option(..., "--keywords", prompt="Keywords (comma-separated)"),
    description: Optional[str] = typer.Option(None, "--description", help="Optional description"),
    entity_names: Optional[str] = typer.Option(None, "--entity-names", help="Entity names (comma-separated)"),
    weight: float = typer.Option(1.0, "--weight", help="Relevance score multiplier"),
) -> None:
    """Interactively create a watch list with keywords and entity names."""
    config = _require_config()
    _open_db(config)
    kw_list = [k.strip() for k in keywords.split(",") if k.strip()]
    en_list = [e.strip() for e in entity_names.split(",") if e.strip()] if entity_names else []
    wl = WatchList.create(
        name=name,
        description=description,
        keywords=json.dumps(kw_list),
        entity_names=json.dumps(en_list) if en_list else None,
        weight=weight,
        created_at=datetime.utcnow(),
    )
    typer.echo(f"Watch list '{wl.name}' added (ID {wl.id}).")


@manage_app.command("list-sources")
def manage_list_sources(
    active_only: bool = typer.Option(False, "--active-only", help="Show only active sources"),
) -> None:
    """Print a table of all sources."""
    config = _require_config()
    _open_db(config)
    q = Source.select().order_by(Source.id)
    if active_only:
        q = q.where(Source.active == True)  # noqa: E712
    sources = list(q)
    if not sources:
        typer.echo("No sources found.")
        return
    typer.echo(f"{'ID':<5} {'Name':<25} {'Type':<8} {'Cred':<6} {'Active':<7} URL")
    typer.echo("-" * 90)
    for s in sources:
        typer.echo(
            f"{s.id:<5} {s.name:<25} {s.type:<8} {s.credibility:<6.2f} "
            f"{'yes' if s.active else 'no':<7} {s.url}"
        )


@manage_app.command("list-accounts")
def manage_list_accounts(
    active_only: bool = typer.Option(False, "--active-only", help="Show only active accounts"),
) -> None:
    """Print a table of all social media accounts."""
    config = _require_config()
    _open_db(config)
    q = Account.select().order_by(Account.id)
    if active_only:
        q = q.where(Account.active == True)  # noqa: E712
    accounts = list(q)
    if not accounts:
        typer.echo("No accounts found.")
        return
    typer.echo(f"{'ID':<5} {'Display Name':<25} {'Platform':<14} {'Handle':<25} {'Pri':<5} Active")
    typer.echo("-" * 85)
    for a in accounts:
        typer.echo(
            f"{a.id:<5} {a.display_name:<25} {a.platform:<14} {a.handle:<25} "
            f"{a.priority:<5} {'yes' if a.active else 'no'}"
        )


@manage_app.command("list-watchlists")
def manage_list_watchlists() -> None:
    """Print a table of all watch lists."""
    config = _require_config()
    _open_db(config)
    wls = list(WatchList.select().order_by(WatchList.id))
    if not wls:
        typer.echo("No watch lists found.")
        return
    typer.echo(f"{'ID':<5} {'Name':<25} {'Weight':<8} {'Active':<7} Keywords")
    typer.echo("-" * 90)
    for wl in wls:
        kws = json.loads(wl.keywords) if wl.keywords else []
        kw_str = ", ".join(kws[:6]) + ("…" if len(kws) > 6 else "")
        typer.echo(
            f"{wl.id:<5} {wl.name:<25} {wl.weight:<8.2f} {'yes' if wl.active else 'no':<7} {kw_str}"
        )


@manage_app.command("disable-source")
def manage_disable_source(
    source_id: int = typer.Argument(..., help="ID of the source to disable"),
) -> None:
    """Set a source to inactive so it is skipped during collection."""
    config = _require_config()
    _open_db(config)
    updated = Source.update(active=False).where(Source.id == source_id).execute()
    if updated:
        typer.echo(f"Source {source_id} disabled.")
    else:
        typer.echo(f"[Error] Source {source_id} not found.")
        raise typer.Exit(code=1)


@manage_app.command("disable-account")
def manage_disable_account(
    account_id: int = typer.Argument(..., help="ID of the account to disable"),
) -> None:
    """Set an account to inactive so it is skipped during collection."""
    config = _require_config()
    _open_db(config)
    updated = Account.update(active=False).where(Account.id == account_id).execute()
    if updated:
        typer.echo(f"Account {account_id} disabled.")
    else:
        typer.echo(f"[Error] Account {account_id} not found.")
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
