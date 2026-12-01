from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

if TYPE_CHECKING:
    from app.news_engine.models import ProcessedNews, RawNews


logger = setup_logger(__name__)


class NewsDB:
    """
    SQLite storage layer for the news engine.

    Responsibilities:
    - Store raw news
    - Store processed news
    - Deduplicate incoming news
    - Calculate current symbol sentiment
    - Provide recent/symbol news queries

    SQLite remains the source of truth.
    """

    def __init__(self):
        cfg = load_yaml_config("news_config.yaml")

        storage_cfg = cfg.get("storage", {})

        signal_cfg = cfg.get("signal", {})

        dedup_cfg = cfg.get("deduplication", {})

        self.db_path = str(
            storage_cfg.get(
                "news_db",
                "data/news.db",
            )
        )

        self.dedup_window_hours = max(
            1,
            int(
                dedup_cfg.get(
                    "window_hours",
                    24,
                )
            ),
        )

        # Sentiment lookback is intentionally separate
        # from duplicate detection.
        self.sentiment_lookback_hours = max(
            1,
            int(
                signal_cfg.get(
                    "lookback_hours",
                    self.dedup_window_hours,
                )
            ),
        )

        self.decay_half_life_hours = float(
            signal_cfg.get(
                "decay_half_life_hours",
                48,
            )
        )

        if self.decay_half_life_hours <= 0:
            self.decay_half_life_hours = 48.0

        db_parent = Path(self.db_path).parent

        db_parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._init()

    def _connect(self) -> sqlite3.Connection:
        """
        Create a configured SQLite connection.

        WAL allows readers to continue while another
        connection is writing, which is useful because
        the news engine has multiple async collectors.
        """
        conn = sqlite3.connect(
            self.db_path,
            timeout=30.0,
        )

        conn.row_factory = sqlite3.Row

        conn.execute("PRAGMA journal_mode=WAL")

        conn.execute("PRAGMA busy_timeout=30000")

        conn.execute("PRAGMA synchronous=NORMAL")

        conn.execute("PRAGMA foreign_keys=ON")

        return conn

    def _init(self) -> None:
        """
        Initialize the database and perform backward-compatible schema
        migrations.

        Migration order is intentional:

            1. Create base tables.
            2. Add columns required by the current application.
            3. Backfill derived fields for legacy rows.
            4. Create indexes that depend on those columns.
            5. Commit atomically.

        This allows an existing news.db created by an older TRADOX
        version to be upgraded without deleting historical news.
        """
        conn = self._connect()

        try:
            # ---------------------------------------------------------
            # 1. Create base tables.
            #
            # Do NOT create indexes here. Existing installations may
            # have older schemas missing columns used by those indexes.
            # ---------------------------------------------------------
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS raw_news (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT DEFAULT '',
                    url TEXT UNIQUE,
                    published_at TEXT,
                    trust_score REAL DEFAULT 0.0,
                    created_at TEXT DEFAULT (datetime('now')),
                    source_type TEXT DEFAULT '',
                    source_name TEXT DEFAULT '',
                    source_id TEXT DEFAULT '',
                    title_hash TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS processed_news (
                    id TEXT PRIMARY KEY,
                    raw_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT,
                    published_at TEXT,
                    trust_score REAL DEFAULT 0.0,
                    affected_symbols TEXT DEFAULT '[]',
                    sentiment_score REAL DEFAULT 0.0,
                    sentiment_label TEXT DEFAULT 'neutral',
                    impact_level TEXT DEFAULT 'low',
                    verified INTEGER DEFAULT 0,
                    verification_source TEXT DEFAULT '',
                    processed_at TEXT DEFAULT (datetime('now')),
                    event_type TEXT DEFAULT 'unknown',
                    verification_status TEXT DEFAULT 'unverified',
                    verification_confidence REAL DEFAULT 0.0,
                    source_type TEXT DEFAULT '',
                    source_name TEXT DEFAULT '',
                    source_id TEXT DEFAULT '',
                    title_hash TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS symbol_sentiment (
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL DEFAULT 'latest',
                    sentiment_score REAL DEFAULT 0.0,
                    news_count INTEGER DEFAULT 0,
                    updated_at TEXT DEFAULT (datetime('now')),
                    PRIMARY KEY (symbol, timeframe)
                );
                """
            )

            # ---------------------------------------------------------
            # 2. Migrate legacy schemas before dependent indexes.
            # ---------------------------------------------------------
            self._add_missing_columns(
                conn,
                "raw_news",
                {
                    "source_type": "TEXT DEFAULT ''",
                    "source_name": "TEXT DEFAULT ''",
                    "source_id": "TEXT DEFAULT ''",
                    "title_hash": "TEXT DEFAULT ''",
                },
            )

            self._add_missing_columns(
                conn,
                "processed_news",
                {
                    "event_type": "TEXT DEFAULT 'unknown'",
                    "verification_status": "TEXT DEFAULT 'unverified'",
                    "verification_confidence": "REAL DEFAULT 0.0",
                    "source_type": "TEXT DEFAULT ''",
                    "source_name": "TEXT DEFAULT ''",
                    "source_id": "TEXT DEFAULT ''",
                    "title_hash": "TEXT DEFAULT ''",
                },
            )

            # ---------------------------------------------------------
            # 3. Backfill derived title hashes for legacy rows.
            # ---------------------------------------------------------
            self._backfill_title_hashes(conn)

            # ---------------------------------------------------------
            # 4. Create indexes only after the schema is current.
            # ---------------------------------------------------------
            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_raw_url
                    ON raw_news(url);

                CREATE INDEX IF NOT EXISTS idx_raw_source_title
                    ON raw_news(source, title_hash);

                CREATE INDEX IF NOT EXISTS idx_raw_created
                    ON raw_news(created_at);

                CREATE INDEX IF NOT EXISTS idx_proc_symbol
                    ON processed_news(affected_symbols);

                CREATE INDEX IF NOT EXISTS idx_proc_processed
                    ON processed_news(processed_at);

                CREATE INDEX IF NOT EXISTS idx_proc_published
                    ON processed_news(published_at);

                CREATE INDEX IF NOT EXISTS idx_proc_title_hash
                    ON processed_news(source, title_hash);

                CREATE INDEX IF NOT EXISTS idx_proc_raw_id
                    ON processed_news(raw_id);
                """
            )

            conn.commit()

        except Exception:
            conn.rollback()
            logger.exception("News DB initialization/migration failed")
            raise

        finally:
            conn.close()

        logger.info("News DB initialized")

    def _backfill_title_hashes(
        self,
        conn: sqlite3.Connection,
    ) -> None:
        """
        Populate title_hash for rows created by older schema versions.

        Only empty/null hashes are updated. Existing hashes are preserved.
        """
        raw_rows = conn.execute(
            """
            SELECT id, title
            FROM raw_news
            WHERE title_hash IS NULL
               OR title_hash = ''
            """
        ).fetchall()

        for row in raw_rows:
            title_hash = self._title_hash(row["title"])
            conn.execute(
                """
                UPDATE raw_news
                SET title_hash = ?
                WHERE id = ?
                """,
                (title_hash, row["id"]),
            )

        processed_rows = conn.execute(
            """
            SELECT id, title
            FROM processed_news
            WHERE title_hash IS NULL
               OR title_hash = ''
            """
        ).fetchall()

        for row in processed_rows:
            title_hash = self._title_hash(row["title"])
            conn.execute(
                """
                UPDATE processed_news
                SET title_hash = ?
                WHERE id = ?
                """,
                (title_hash, row["id"]),
            )

        if raw_rows or processed_rows:
            logger.info(
                "News DB legacy title hashes backfilled: "
                f"raw={len(raw_rows)}, "
                f"processed={len(processed_rows)}"
            )

    @staticmethod
    def _add_missing_columns(
        conn: sqlite3.Connection,
        table: str,
        columns: dict[str, str],
    ) -> None:
        existing_columns = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }

        for name, definition in columns.items():
            if name in existing_columns:
                continue

            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    @staticmethod
    def _normalize_title(
        title: str,
    ) -> str:
        """
        Normalize titles so trivial formatting differences
        don't bypass duplicate detection.
        """
        text = str(title or "").lower()

        text = re.sub(
            r"\s+",
            " ",
            text,
        )

        text = re.sub(
            r"[^\w\s]",
            "",
            text,
        )

        return text.strip()

    @classmethod
    def _title_hash(
        cls,
        title: str,
    ) -> str:
        normalized = cls._normalize_title(title)

        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @staticmethod
    def _parse_timestamp(
        timestamp: str | None,
    ) -> datetime | None:
        if not timestamp:
            return None

        try:
            dt = datetime.fromisoformat(
                str(timestamp).replace(
                    "Z",
                    "+00:00",
                )
            )

            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)

            return dt

        except (
            ValueError,
            TypeError,
        ):
            return None

    def url_exists(
        self,
        url: str,
    ) -> bool:
        if not url:
            return False

        conn = self._connect()

        try:
            row = conn.execute(
                """
                SELECT 1
                FROM raw_news
                WHERE url = ?
                LIMIT 1
                """,
                (url,),
            ).fetchone()

            return row is not None

        finally:
            conn.close()

    def is_duplicate(
        self,
        source: str,
        title: str,
        url: str = "",
    ) -> bool:
        """
        Check whether a news item already exists.

        URL match is global because an identical article URL
        represents the same article.

        Title match is scoped to the source and dedup window
        because different sources can legitimately publish
        similarly titled stories.
        """
        source = str(source or "").strip()

        title_hash = self._title_hash(title)

        conn = self._connect()

        try:
            if url:
                row = conn.execute(
                    """
                    SELECT 1
                    FROM raw_news
                    WHERE url = ?
                    LIMIT 1
                    """,
                    (url,),
                ).fetchone()

                if row is not None:
                    return True

            row = conn.execute(
                """
                SELECT 1
                FROM raw_news
                WHERE source = ?
                  AND title_hash = ?
                  AND created_at >= datetime(
                      'now',
                      ?
                  )
                LIMIT 1
                """,
                (
                    source,
                    title_hash,
                    f"-{self.dedup_window_hours} hours",
                ),
            ).fetchone()

            return row is not None

        finally:
            conn.close()

    def save_raw(
        self,
        news: RawNews,
    ) -> bool:
        """
        Save a raw news item.

        Returns:
            True  -> newly inserted
            False -> duplicate or database failure

        Deduplication happens inside the same write
        transaction to avoid a check-then-insert race.
        """
        title = str(news.title or "").strip()

        source = str(news.source or "").strip()

        url = str(news.url or "").strip()

        if not title or not source:
            return False

        title_hash = self._title_hash(title)

        conn = self._connect()

        try:
            # Serialize this write transaction so two concurrent
            # collectors cannot both pass the title check.
            conn.execute("BEGIN IMMEDIATE")

            if url:
                existing = conn.execute(
                    """
                    SELECT 1
                    FROM raw_news
                    WHERE url = ?
                    LIMIT 1
                    """,
                    (url,),
                ).fetchone()

                if existing is not None:
                    conn.rollback()
                    return False

            existing = conn.execute(
                """
                SELECT 1
                FROM raw_news
                WHERE source = ?
                  AND title_hash = ?
                  AND created_at >= datetime(
                      'now',
                      ?
                  )
                LIMIT 1
                """,
                (
                    source,
                    title_hash,
                    f"-{self.dedup_window_hours} hours",
                ),
            ).fetchone()

            if existing is not None:
                conn.rollback()
                return False

            conn.execute(
                """
                INSERT INTO raw_news (
                    id,
                    source,
                    title,
                    content,
                    url,
                    published_at,
                    trust_score,
                    source_type,
                    source_name,
                    source_id,
                    title_hash
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    news.raw_id,
                    source,
                    title,
                    str(news.content or ""),
                    url,
                    news.published_at,
                    float(news.trust_score),
                    getattr(
                        news,
                        "source_type",
                        "",
                    ),
                    getattr(
                        news,
                        "source_name",
                        "",
                    ),
                    getattr(
                        news,
                        "source_id",
                        "",
                    ),
                    title_hash,
                ),
            )

            conn.commit()
            return True

        except sqlite3.IntegrityError as exc:
            conn.rollback()

            # A unique URL or primary-key collision is simply
            # another form of duplicate ingestion.
            logger.debug(f"Raw news duplicate ignored: {exc}")

            return False

        except Exception as exc:
            conn.rollback()

            logger.error(f"save_raw error: {exc}")

            return False

        finally:
            conn.close()

    def save_processed(
        self,
        news: ProcessedNews,
    ) -> bool:
        """
        Save processed news.

        Returns True when the record is successfully stored.
        """
        title = str(news.title or "").strip()

        if not title:
            return False

        processed_id = f"{news.raw_id}_proc"

        title_hash = self._title_hash(title)

        conn = self._connect()

        try:
            conn.execute(
                """
                INSERT INTO processed_news (
                    id,
                    raw_id,
                    source,
                    title,
                    url,
                    published_at,
                    trust_score,
                    affected_symbols,
                    sentiment_score,
                    sentiment_label,
                    impact_level,
                    verified,
                    verification_source,
                    processed_at,
                    event_type,
                    verification_status,
                    verification_confidence,
                    source_type,
                    source_name,
                    source_id,
                    title_hash
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                ON CONFLICT(id) DO UPDATE SET
                    raw_id = excluded.raw_id,
                    source = excluded.source,
                    title = excluded.title,
                    url = excluded.url,
                    published_at = excluded.published_at,
                    trust_score = excluded.trust_score,
                    affected_symbols = excluded.affected_symbols,
                    sentiment_score = excluded.sentiment_score,
                    sentiment_label = excluded.sentiment_label,
                    impact_level = excluded.impact_level,
                    verified = excluded.verified,
                    verification_source = excluded.verification_source,
                    processed_at = excluded.processed_at,
                    event_type = excluded.event_type,
                    verification_status = excluded.verification_status,
                    verification_confidence =
                        excluded.verification_confidence,
                    source_type = excluded.source_type,
                    source_name = excluded.source_name,
                    source_id = excluded.source_id,
                    title_hash = excluded.title_hash
                """,
                (
                    processed_id,
                    news.raw_id,
                    news.source,
                    title,
                    news.url,
                    news.published_at,
                    float(news.trust_score),
                    json.dumps(news.affected_symbols),
                    float(news.sentiment_score),
                    news.sentiment_label,
                    news.impact_level,
                    int(news.verified),
                    news.verification_source,
                    news.processed_at,
                    getattr(
                        news,
                        "event_type",
                        "unknown",
                    ),
                    getattr(
                        news,
                        "verification_status",
                        "unverified",
                    ),
                    float(
                        getattr(
                            news,
                            "verification_confidence",
                            0.0,
                        )
                    ),
                    getattr(
                        news,
                        "source_type",
                        "",
                    ),
                    getattr(
                        news,
                        "source_name",
                        "",
                    ),
                    getattr(
                        news,
                        "source_id",
                        "",
                    ),
                    title_hash,
                ),
            )

            conn.commit()
            return True

        except Exception as exc:
            conn.rollback()

            logger.error(f"save_processed error: {exc}")

            return False

        finally:
            conn.close()

    def update_symbol_sentiment(
        self,
        symbol: str,
        score: float,
        count: int,
    ) -> None:
        """
        Maintain the latest sentiment cache.

        The dynamic calculation in get_symbol_sentiment()
        remains the source of truth.
        """
        symbol = str(symbol or "").strip().upper()

        if not symbol:
            return

        conn = self._connect()

        try:
            conn.execute(
                """
                INSERT INTO symbol_sentiment (
                    symbol,
                    timeframe,
                    sentiment_score,
                    news_count,
                    updated_at
                )
                VALUES (
                    ?, 'latest', ?, ?, datetime('now')
                )
                ON CONFLICT(symbol, timeframe)
                DO UPDATE SET
                    sentiment_score =
                        excluded.sentiment_score,
                    news_count =
                        excluded.news_count,
                    updated_at =
                        excluded.updated_at
                """,
                (
                    symbol,
                    float(score),
                    int(count),
                ),
            )

            conn.commit()

        finally:
            conn.close()

    def get_symbol_sentiment(
        self,
        symbol: str,
    ) -> dict[str, Any]:
        """
        Calculate time-decayed sentiment for a symbol.

        More recent articles contribute more strongly than
        older articles.
        """
        symbol = str(symbol or "").strip().upper()

        if not symbol:
            return {
                "score": 0.0,
                "count": 0,
                "updated_at": None,
            }

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT
                    sentiment_score,
                    published_at,
                    processed_at
                FROM processed_news
                WHERE affected_symbols LIKE ?
                  AND processed_at >= datetime(
                      'now',
                      ?
                  )
                ORDER BY processed_at DESC
                """,
                (
                    f'%"{symbol}"%',
                    (f"-{self.sentiment_lookback_hours} hours"),
                ),
            ).fetchall()

        finally:
            conn.close()

        if not rows:
            return {
                "score": 0.0,
                "count": 0,
                "updated_at": None,
            }

        now = datetime.now(timezone.utc)

        weighted_sum = 0.0
        weight_sum = 0.0
        valid_count = 0

        for row in rows:
            timestamp = row["published_at"] or row["processed_at"]

            dt = self._parse_timestamp(timestamp)

            if dt is None:
                continue

            age_hours = max(
                0.0,
                (now - dt).total_seconds() / 3600.0,
            )

            weight = 0.5 ** (age_hours / self.decay_half_life_hours)

            sentiment_score = float(row["sentiment_score"] or 0.0)

            weighted_sum += sentiment_score * weight

            weight_sum += weight
            valid_count += 1

        score = weighted_sum / weight_sum if weight_sum > 0 else 0.0

        return {
            "score": float(score),
            "count": valid_count,
            "updated_at": rows[0]["processed_at"],
        }

    @staticmethod
    def _validate_hours(
        hours: int,
    ) -> int:
        hours = int(hours)

        if hours <= 0:
            raise ValueError("hours must be greater than 0")

        return hours

    def get_recent_processed(
        self,
        hours: int = 24,
    ) -> list[dict[str, Any]]:
        hours = self._validate_hours(hours)

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT *
                FROM processed_news
                WHERE processed_at >= datetime(
                    'now',
                    ?
                )
                ORDER BY processed_at DESC
                """,
                (f"-{hours} hours",),
            ).fetchall()

            return [dict(row) for row in rows]

        finally:
            conn.close()

    def get_recent(
        self,
        hours: int = 24,
    ) -> list[dict[str, Any]]:
        return self.get_recent_processed(hours)

    def get_recent_news(
        self,
        hours: int = 24,
    ) -> list[dict[str, Any]]:
        return self.get_recent_processed(hours)

    def get_symbol_news(
        self,
        symbol: str,
        hours: int = 24,
    ) -> list[dict[str, Any]]:
        hours = self._validate_hours(hours)

        symbol = str(symbol or "").strip().upper()

        if not symbol:
            return []

        conn = self._connect()

        try:
            rows = conn.execute(
                """
                SELECT *
                FROM processed_news
                WHERE affected_symbols LIKE ?
                  AND processed_at >= datetime(
                      'now',
                      ?
                  )
                ORDER BY processed_at DESC
                """,
                (
                    f'%"{symbol}"%',
                    f"-{hours} hours",
                ),
            ).fetchall()

            return [dict(row) for row in rows]

        finally:
            conn.close()


news_db = NewsDB()
