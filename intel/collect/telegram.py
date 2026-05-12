"""Telegram channel collector via Telethon."""
from __future__ import annotations
import asyncio
from datetime import datetime, timedelta


class TelegramCollector:
    """Reads public Telegram channels using Telethon MTProto client."""

    def __init__(self, config: dict) -> None:
        self.config = config
        self.errors: list[dict] = []

    def collect(self, account) -> list[dict]:
        try:
            return asyncio.run(self._collect_async(account))
        except Exception as exc:
            self.errors.append({"source": account.handle, "error": str(exc)})
            return []

    async def _collect_async(self, account) -> list[dict]:
        from intel import config as cfg
        from telethon import TelegramClient
        from telethon.errors import ChannelPrivateError

        api_id = self.config.get("telegram_api_id", "")
        api_hash = self.config.get("telegram_api_hash", "")
        if not api_id or not api_hash:
            return []

        session_path = str(cfg.PROJECT_ROOT / "data" / "telegram.session")
        lookback_hours = self.config.get("lookback_hours", 48)
        cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
        max_items = self.config.get("max_articles_per_source", 20)

        client = TelegramClient(session_path, int(api_id), api_hash)
        await client.start()

        results: list[dict] = []
        try:
            async for msg in client.iter_messages(account.handle, limit=max_items * 2):
                if not msg.text:
                    continue
                msg_dt = msg.date.replace(tzinfo=None) if msg.date else None
                if msg_dt and msg_dt < cutoff:
                    break
                title = msg.text[:100].replace("\n", " ")
                results.append({
                    "title": title,
                    "content": msg.text,
                    "url": f"https://t.me/{account.handle.lstrip('@')}/{msg.id}",
                    "published_at": msg_dt,
                    "account_id": account.id,
                    "source_type": "social",
                    "priority_flag": account.priority == 1,
                })
                if len(results) >= max_items:
                    break
        except ChannelPrivateError:
            self.errors.append({"source": account.handle, "error": "Channel is private"})
        finally:
            await client.disconnect()

        return results

    def run_all(self, accounts: list) -> int:
        from intel.db import Article, _db
        from intel.process.dedup import compute_hash, deduplicate

        try:
            _db.connect(reuse_if_open=True)
        except Exception:
            pass

        telegram_accounts = [a for a in accounts if a.platform == "telegram"]
        total = 0

        for account in telegram_accounts:
            try:
                raw = self.collect(account)
            except Exception as exc:
                self.errors.append({"source": account.handle, "error": str(exc)})
                continue

            for art in raw:
                art["content_hash"] = compute_hash(art.get("title", ""), art.get("content", ""))

            for art in deduplicate(raw):
                try:
                    Article.create(
                        source_id=art.get("source_id"),
                        account_id=art.get("account_id"),
                        url=art.get("url"),
                        title=art.get("title", ""),
                        content=art.get("content", ""),
                        published_at=art.get("published_at"),
                        fetched_at=datetime.utcnow(),
                        content_hash=art["content_hash"],
                        source_type=art.get("source_type", "social"),
                        priority_flag=art.get("priority_flag", False),
                    )
                    total += 1
                except Exception:
                    pass

        return total
