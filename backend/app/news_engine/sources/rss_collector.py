from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import feedparser
import httpx

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.news_engine.models import RawNews
from app.news_engine.news_db import news_db

logger = setup_logger(__name__)


class RSSCollector:
    def __init__(self) -> None:
        cfg = load_yaml_config("news_config.yaml")
        rss_cfg = cfg.get("sources", {}).get("rss", {}) or {}
        self.enabled = bool(rss_cfg.get("enabled", False))
        self.feeds: list[dict] = list(rss_cfg.get("feeds") or [])
        self.timeout = float(rss_cfg.get("timeout_seconds", 20.0))
        self.max_retries = int(rss_cfg.get("max_retries", 3))
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": (
                "application/rss+xml, application/atom+xml, "
                "application/xml, text/xml, */*"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }

    @staticmethod
    def _make_id(feed_name: str, item_url: str) -> str:
        return hashlib.sha256(f"rss:{feed_name}:{item_url}".encode()).hexdigest()

    @staticmethod
    def _normalize_timestamp(entry: Any) -> str:
        """Real publish time only — never datetime.now() fallback."""
        # 1. Try structured parsed times
        for key in ("published_parsed", "updated_parsed"):
            parsed_time = entry.get(key)
            if parsed_time:
                try:
                    return datetime(
                        int(parsed_time.tm_year),
                        int(parsed_time.tm_mon),
                        int(parsed_time.tm_mday),
                        int(parsed_time.tm_hour),
                        int(parsed_time.tm_min),
                        int(parsed_time.tm_sec),
                        tzinfo=timezone.utc,
                    ).isoformat()
                except (AttributeError, ValueError, TypeError):
                    pass

        # 2. Try raw string dates
        for key in ("published", "updated", "pubDate", "date"):
            raw = str(entry.get(key) or "").strip()
            if not raw:
                continue

            # ISO 8601
            try:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc).isoformat()
            except ValueError:
                pass

            # RFC 2822 email date
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc).isoformat()
            except (TypeError, ValueError, IndexError):
                pass

            # Common regional date formats (SEBI/RBI/Indian sources)
            formats = (
                "%d %b, %Y %z",
                "%d %b, %Y",
                "%d/%m/%Y %H:%M:%S",
                "%d/%m/%Y %H:%M",
                "%d/%m/%Y",
                "%d-%m-%Y %H:%M:%S",
                "%d-%m-%Y %H:%M",
                "%d-%m-%Y",
                "%d-%b-%Y %H:%M:%S",
                "%d-%b-%Y %H:%M",
                "%d-%b-%Y",
                "%d %b %Y %H:%M:%S",
                "%d %b %Y",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%Y-%m-%d",
            )
            for fmt in formats:
                try:
                    dt = datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
                    return dt.isoformat()
                except ValueError:
                    continue

        return ""

    @staticmethod
    def _get_content(entry: Any, title: str) -> str:
        content = entry.get("summary") or entry.get("description")
        if not content:
            content_list = entry.get("content") or []
            if (
                isinstance(content_list, list)
                and content_list
                and isinstance(content_list[0], dict)
            ):
                content = content_list[0].get("value", "")
        return str(content or title or "").strip()[:4000]

    async def _http_get(self, client: httpx.AsyncClient, url: str) -> httpx.Response:
        delay = 0.8
        last_exc: Exception | None = None
        for attempt in range(max(1, self.max_retries)):
            try:
                resp = await client.get(url)
                if resp.status_code == 404:
                    return resp
                if resp.status_code in (429, 500, 502, 503, 504):
                    if attempt + 1 >= self.max_retries:
                        return resp
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 8.0)
                    continue
                return resp
            except httpx.RequestError as exc:
                last_exc = exc
                if attempt + 1 >= self.max_retries:
                    raise
                await asyncio.sleep(delay)
                delay = min(delay * 2, 8.0)
        if last_exc:
            raise last_exc
        raise RuntimeError("RSS GET failed")

    async def fetch_feed(
        self, client: httpx.AsyncClient, feed_cfg: dict
    ) -> list[RawNews]:
        name = str(feed_cfg.get("name") or "rss").strip()
        url = str(feed_cfg.get("url") or "").strip()
        trust = float(feed_cfg.get("trust_score") or 0.0)
        stats = {
            "status": 0,
            "final_url": "",
            "content_type": "",
            "parsed": 0,
            "new": 0,
            "duplicates": 0,
            "skipped": 0,
            "failed": 0,
        }
        results: list[RawNews] = []

        if not self.enabled or not url:
            stats["failed"] = 1
            logger.warning(f"RSS skip {name}: enabled={self.enabled} url={bool(url)}")
            return results

        try:
            response = await self._http_get(client, url)
            stats["status"] = int(response.status_code)
            stats["final_url"] = str(response.url)
            stats["content_type"] = response.headers.get("content-type", "")

            if response.status_code != 200:
                stats["failed"] = 1
                logger.warning(
                    f"RSS {name}: status={response.status_code} "
                    f"url={url} final={stats['final_url']} "
                    f"ctype={stats['content_type']!r}"
                )
                return results

            parsed = feedparser.parse(response.content)
            entries = list(getattr(parsed, "entries", None) or [])
            stats["parsed"] = len(entries)
            bozo = bool(getattr(parsed, "bozo", False))

            if bozo and not entries:
                stats["failed"] = 1
                bozo_ex = getattr(parsed, "bozo_exception", None)
                logger.warning(
                    f"RSS {name}: status=200 parse_failed entries=0 "
                    f"url={url} final={stats['final_url']} "
                    f"ctype={stats['content_type']!r} bozo={bozo_ex!r}"
                )
                return results

            if bozo and entries:
                logger.info(
                    f"RSS {name}: status=200 bozo_with_entries={len(entries)} "
                    f"(accepted)"
                )

            for entry in entries:
                item_url = str(entry.get("link") or "").strip()
                title = str(entry.get("title") or "").strip()
                if not item_url or not title:
                    stats["skipped"] += 1
                    continue
                published_at = self._normalize_timestamp(entry)
                if not published_at:
                    stats["skipped"] += 1
                    continue

                news = RawNews(
                    source=name,
                    title=title[:200],
                    content=self._get_content(entry, title),
                    url=item_url,
                    published_at=published_at,
                    trust_score=trust,
                    raw_id=self._make_id(name, item_url),
                    source_type="media",
                    source_name=name,
                    source_id=item_url,
                )
                try:
                    if news_db.save_raw(news):
                        results.append(news)
                        stats["new"] += 1
                    else:
                        stats["duplicates"] += 1
                except Exception as exc:
                    stats["failed"] += 1
                    logger.warning(f"RSS {name} save error: {exc}")

            logger.info(
                f"RSS {name}: status={stats['status']} "
                f"parsed={stats['parsed']} new={stats['new']} "
                f"duplicates={stats['duplicates']} "
                f"skipped={stats['skipped']} failed={stats['failed']}"
            )
        except httpx.RequestError as exc:
            stats["failed"] = 1
            logger.warning(f"RSS {name}: connection error url={url} err={exc}")
        except Exception as exc:
            stats["failed"] = 1
            logger.warning(f"RSS {name}: fetch failed url={url} err={exc}")

        return results

    async def collect_all(self) -> list[RawNews]:
        if not self.enabled:
            return []
        if not self.feeds:
            logger.warning("No RSS feeds configured")
            return []

        logger.info(f"RSS cycle started feeds={len(self.feeds)}")
        all_news: list[RawNews] = []
        healthy = 0
        failed = 0

        async with httpx.AsyncClient(
            headers=self.headers,
            timeout=self.timeout,
            follow_redirects=True,
        ) as client:
            for feed_cfg in self.feeds:
                try:
                    batch = await self.fetch_feed(client, feed_cfg)
                    all_news.extend(batch)
                    healthy += 1
                except Exception as exc:
                    failed += 1
                    logger.warning(f"RSS feed task failed: {exc}")

        logger.info(
            f"RSS cycle complete: feeds={len(self.feeds)} "
            f"healthy={healthy} failed={failed} "
            f"new_total={len(all_news)}"
        )
        return all_news
