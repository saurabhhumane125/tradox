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


class BSEScraper:
    HOME_URL = "https://www.bseindia.com/corporates/ann.aspx"
    API_URL = "https://api.bseindia.com/BseIndiaAPI/api/AnnCategoryData/w"

    def __init__(self):
        cfg = load_yaml_config("news_config.yaml")
        bse_cfg = cfg.get("sources", {}).get("bse", {})

        self.enabled = bool(bse_cfg.get("enabled", False))
        self.trust_score = float(bse_cfg.get("trust_score", 1.0))

        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/128.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.bseindia.com/",
            "Origin": "https://www.bseindia.com",
        }
        self.timeout = 15.0

    @staticmethod
    def _normalize_timestamp(value: Any) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        formats = (
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%d/%m/%Y %H:%M:%S",
            "%d-%m-%Y %H:%M:%S",
        )
        for fmt in formats:
            try:
                dt = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
                return dt.isoformat()
            except ValueError:
                continue
        return ""

    async def fetch(self) -> list[RawNews]:
        if not self.enabled:
            return []

        results: list[RawNews] = []
        try:
            async with httpx.AsyncClient(
                headers=self.headers,
                timeout=self.timeout,
                follow_redirects=True,
            ) as client:
                await client.get(self.HOME_URL)
                resp = await client.get(
                    self.API_URL,
                    params={
                        "strCat": "-1",
                        "strPrevDate": "",
                        "strScrip": "",
                        "strSearch": "P",
                        "strToDate": "",
                        "strType": "C",
                    },
                )
                if resp.status_code != 200 or not resp.text.startswith("{"):
                    logger.debug("BSE API returned non-JSON response (blocked)")
                    return []

                payload = resp.json()
                data = payload.get("Table", []) if isinstance(payload, dict) else []

                for item in data:
                    if not isinstance(item, dict):
                        continue
                    subject = str(
                        item.get("HEADLINE") or item.get("NEWSSUB") or ""
                    ).strip()
                    if not subject:
                        continue

                    published_at = self._normalize_timestamp(
                        item.get("NEWS_DT") or item.get("DT_TM")
                    )
                    if not published_at:
                        continue

                    symbol = str(
                        item.get("SCRIP_CD") or item.get("SYMBOL") or ""
                    ).upper()
                    raw_id = hashlib.sha256(
                        f"BSE|{symbol}|{subject}|{published_at}".encode()
                    ).hexdigest()

                    news = RawNews(
                        source="BSE_OFFICIAL",
                        title=f"{symbol}: {subject}" if symbol else subject,
                        content=subject,
                        url=f"bse://announcement/{raw_id}",
                        published_at=published_at,
                        trust_score=self.trust_score,
                        raw_id=raw_id,
                        source_type="official",
                        source_name="BSE",
                        source_id=raw_id,
                    )
                    if news_db.save_raw(news):
                        results.append(news)

        except Exception as exc:
            logger.debug(f"BSE fetch error: {exc}")

        logger.info(f"BSE announcements collected={len(results)} new={len(results)}")
        return results


bse_scraper = BSEScraper()
