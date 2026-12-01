from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.news_engine.models import RawNews
from app.news_engine.news_db import news_db

logger = setup_logger(__name__)


class NSEScraper:
    """
    Collects corporate announcements from the NSE public API.

    Production behavior:
    - Establishes a valid NSE session (cookies) before hitting the API.
    - Accepts both list and dict payload shapes.
    - Deduplicates via NewsDB.
    """

    DEFAULT_URL = "https://www.nseindia.com/api/corporate-announcements"
    HOME_URL = "https://www.nseindia.com/"

    def __init__(self):
        cfg = load_yaml_config("news_config.yaml")
        nse_cfg = cfg.get("sources", {}).get("nse", {})

        self.enabled = bool(nse_cfg.get("enabled", False))
        self.url = str(nse_cfg.get("url", self.DEFAULT_URL)).strip()
        self.trust_score = float(nse_cfg.get("trust_score", 1.0))

        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/140.0 Safari/537.36"
            ),
            "Accept": "application/json,text/plain,*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.nseindia.com/",
        }

        self.timeout = 20.0

    @staticmethod
    def _get_value(item: dict[str, Any], *keys: str) -> str:
        for key in keys:
            value = item.get(key)
            if value is None:
                continue
            text = str(value).strip()
            if text:
                return text
        return ""

    @staticmethod
    def _normalize_timestamp(value: Any) -> str:
        """
        Normalize NSE announcement timestamps to ISO-8601 UTC.
        Returns empty string when timestamp cannot be parsed.
        """
        if isinstance(value, datetime):
            dt = value
        else:
            text = str(value or "").strip()
            if not text:
                return ""

            formats = (
                "%d-%b-%Y %H:%M:%S",
                "%d-%b-%Y %H:%M",
                "%d-%m-%Y %H:%M:%S",
                "%d-%m-%Y %H:%M",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
            )

            dt = None
            for fmt in formats:
                try:
                    dt = datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue

            if dt is None:
                try:
                    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
                except ValueError:
                    return ""

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(timezone.utc).isoformat()

    @staticmethod
    def _announcement_url(item: dict[str, Any]) -> str:
        url = NSEScraper._get_value(
            item,
            "attchmntFile",
            "attachment",
            "attachmentUrl",
            "url",
            "link",
        )
        if not url:
            return ""
        if url.startswith("//"):
            return f"https:{url}"
        if url.startswith("/"):
            return f"https://www.nseindia.com{url}"
        return url

    @staticmethod
    def _make_raw_id(
        item: dict[str, Any],
        symbol: str,
        subject: str,
        published_at: str,
        url: str,
    ) -> str:
        source_id = NSEScraper._get_value(
            item,
            "id",
            "announcementId",
            "announcement_id",
            "seq_id",
            "seqId",
        )
        if source_id:
            identity = f"NSE|SOURCE_ID|{source_id}"
        else:
            identity = f"NSE|{symbol}|{subject}|{published_at}|{url}"
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()

    async def fetch(self) -> list[RawNews]:
        if not self.enabled:
            return []

        try:
            async with httpx.AsyncClient(
                headers=self.headers,
                timeout=self.timeout,
                follow_redirects=True,
            ) as client:
                # Warm-up: establish NSE session cookies
                try:
                    await client.get(self.HOME_URL)
                except Exception as warm_err:
                    logger.debug(f"NSE warm-up warning: {warm_err}")

                response = await client.get(
                    self.url,
                    params={"index": "equities"},
                )
                response.raise_for_status()

        except httpx.HTTPStatusError as exc:
            logger.warning(f"NSE HTTP error: {exc.response.status_code}")
            return []
        except httpx.RequestError as exc:
            logger.warning(f"NSE connection error: {exc}")
            return []
        except Exception as exc:
            logger.error(f"NSE request error: {exc}")
            return []

        content_type = response.headers.get("content-type", "")
        if "json" not in content_type.lower():
            logger.warning(
                f"NSE non-JSON response: status={response.status_code} "
                f"ctype={content_type!r} body[:150]={response.text[:150]!r}"
            )
            return []

        try:
            payload = response.json()
        except ValueError as exc:
            logger.error(f"NSE returned invalid JSON: {exc}")
            return []

        # NSE may return a direct list OR a {"data": [...]} dict
        if isinstance(payload, list):
            data = payload
        elif isinstance(payload, dict):
            data = payload.get("data", [])
            if not isinstance(data, list):
                logger.warning(
                    f"NSE 'data' field not a list. Keys={list(payload.keys())[:10]}"
                )
                return []
        else:
            logger.warning(f"NSE unexpected payload type: {type(payload).__name__}")
            return []

        results: list[RawNews] = []

        for item in data:
            if not isinstance(item, dict):
                continue

            symbol = self._get_value(item, "symbol", "symbolName", "sm_name").upper()

            subject = self._get_value(
                item, "subject", "desc", "description", "title", "attchmntText"
            )
            if not subject:
                continue

            company = self._get_value(item, "companyName", "company", "sm_name")

            title = f"{symbol}: {subject}" if symbol else subject
            content = subject
            if company:
                content = f"{content} | Company: {company}"

            published_at = self._normalize_timestamp(
                self._get_value(item, "an_dt", "announcementDate", "date", "timestamp")
            )
            if not published_at:
                logger.debug(
                    f"Skipping NSE announcement, bad timestamp: {subject[:80]}"
                )
                continue

            url = self._announcement_url(item)

            raw_id = self._make_raw_id(
                item=item,
                symbol=symbol,
                subject=subject,
                published_at=published_at,
                url=url,
            )

            news = RawNews(
                source="NSE_OFFICIAL",
                title=title[:200],
                content=content[:4000],
                url=url or f"nse://announcement/{raw_id}",
                published_at=published_at,
                trust_score=self.trust_score,
                raw_id=raw_id,
                source_type="official",
                source_name="NSE",
                source_id=raw_id,
            )

            try:
                if news_db.save_raw(news):
                    results.append(news)
            except Exception as exc:
                logger.error(f"Failed to save NSE announcement {raw_id}: {exc}")

        logger.info(f"NSE announcements collected={len(data)} new={len(results)}")
        return results


nse_scraper = NSEScraper()
