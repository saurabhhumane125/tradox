import csv
import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.core.logger import setup_logger
from app.data_engine.storage.sqlite_handler import SQLiteHandler

logger = setup_logger(__name__)


def matured_through(now: datetime) -> str:
    """Today's daily outcome is not final before the EOD refresh window."""
    now = now.astimezone(ZoneInfo("Asia/Kolkata"))
    cutoff = now.date() if now.hour >= 16 else now.date() - timedelta(days=1)
    return cutoff.isoformat()


class PredictionAuditor:
    """
    Stores multi-horizon predictions (T+1 to T+30 days) and automatically evaluates
    their accuracy when target dates arrive. Exports transparent audit CSVs.
    """

    def __init__(self):
        self.db_path = (
            Path(get_settings().sqlite_db_path).parent / "predictions_audit.db"
        )
        self.csv_export_path = Path(
            "D:/tradox/data/exports/multi_horizon_audit_pivoted.csv"
        )
        self.csv_export_path.parent.mkdir(parents=True, exist_ok=True)
        self.sqlite = SQLiteHandler()
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS swing_audits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                prediction_date TEXT NOT NULL,
                target_date TEXT NOT NULL,
                horizon_days INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                start_price REAL NOT NULL,
                predicted_direction TEXT NOT NULL,
                predicted_target REAL NOT NULL,
                confidence_pct REAL NOT NULL,
                models_used TEXT,
                actual_price REAL,
                actual_direction TEXT,
                error_pct REAL,
                directional_correct INTEGER,
                status TEXT DEFAULT 'PENDING',
                resolved_at TEXT
            );
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_status ON swing_audits(status, target_date);"
        )
        conn.commit()
        conn.close()

    def log_forecast(
        self,
        symbol: str,
        start_price: float,
        horizon_days: int,
        predicted_direction: str,
        predicted_target: float,
        confidence_pct: float,
        models_used: list | None = None,
    ) -> int:
        pred_date = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        # Calendar days to target (trading-day alignment happens at resolve)
        target_date = pred_date + timedelta(days=int(horizon_days))

        pred_s = pred_date.isoformat()
        tgt_s = target_date.isoformat()
        sym = symbol.upper()
        models_json = json.dumps(models_used or ["LightGBM", "FinBERT", "FII_Flow"])

        conn = sqlite3.connect(self.db_path)
        try:
            # Serialize the check/insert without changing the schema or WAL policy.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT id FROM swing_audits
                   WHERE prediction_date=? AND symbol=? AND horizon_days=?
                   LIMIT 1""",
                (pred_s, sym, int(horizon_days)),
            ).fetchone()

            if row is not None:
                # First forecast wins. A page refresh must never rewrite evidence
                # or erase an already resolved outcome.
                conn.commit()
                return int(row[0])

            cur = conn.execute(
                """INSERT INTO swing_audits
                   (created_at, prediction_date, target_date, horizon_days, symbol,
                    start_price, predicted_direction, predicted_target, confidence_pct, models_used)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.utcnow().isoformat(),
                    pred_s,
                    tgt_s,
                    int(horizon_days),
                    sym,
                    float(start_price),
                    predicted_direction.upper(),
                    float(predicted_target),
                    float(confidence_pct),
                    models_json,
                ),
            )
            rid = int(cur.lastrowid or 0)
            conn.commit()
            return rid
        finally:
            conn.close()

    async def auto_resolve_matured_predictions(self) -> dict:
        """
        Resolve PENDING rows when we have a daily close ON or BEFORE target_date
        (controlled by prediction_config.yaml → audit.resolve_mode).
        """
        import polars as pl

        from app.core.config import load_yaml_config

        pred_cfg = load_yaml_config("prediction_config.yaml")
        audit_cfg = pred_cfg.get("audit", {})
        resolve_mode = audit_cfg.get("resolve_mode", "exact")
        stale_days = audit_cfg.get("stale_pending_days", 45)

        today_str = matured_through(datetime.now(ZoneInfo("Asia/Kolkata")))
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        pending = conn.execute(
            "SELECT * FROM swing_audits WHERE status='PENDING' AND target_date <= ?",
            (today_str,),
        ).fetchall()

        resolved_count = 0
        correct_count = 0
        stale_closed = 0

        try:
            for row in pending:
                symbol = str(row["symbol"])
                target_date = str(row["target_date"])[:10]
                start_price = float(row["start_price"])
                predicted_target = float(row["predicted_target"])
                predicted_direction = str(row["predicted_direction"]).upper()
                pred_date = str(row["prediction_date"])[:10]

                # Stale guard: close PENDING rows older than stale_days
                try:
                    days_pending = (date.today() - date.fromisoformat(pred_date)).days
                    if days_pending > stale_days:
                        conn.execute(
                            "UPDATE swing_audits SET status='STALE', resolved_at=? WHERE id=?",
                            (datetime.utcnow().isoformat(), int(row["id"])),
                        )
                        stale_closed += 1
                        continue
                except Exception:
                    pass

                actual_price: float | None = None

                # 1) Prefer OHLCV daily table
                df = await self.sqlite.get_daily_candles(symbol, days=60)
                if not df.is_empty():
                    date_col = (
                        "date"
                        if "date" in df.columns
                        else ("datetime" if "datetime" in df.columns else None)
                    )
                    if date_col and "close" in df.columns:
                        d2 = df.with_columns(
                            pl.col(date_col)
                            .cast(pl.Utf8)
                            .str.replace(r"[T ].*$", "")
                            .str.slice(0, 10)
                            .alias("_d")
                        ).sort("_d")

                        # A missing newer daily candle is not evidence that the
                        # target was a holiday. Wait for coverage through target.
                        if str(d2["_d"][-1]) < target_date:
                            hit = d2.head(0)
                        elif resolve_mode == "last_session_on_or_before":
                            hit = d2.filter(pl.col("_d") <= target_date).tail(1)
                        else:
                            hit = d2.filter(pl.col("_d") == target_date)

                        if not hit.is_empty():
                            actual_price = float(hit["close"][-1])

                # 2) Fallback: feature parquet
                if actual_price is None:
                    try:
                        from app.feature_engine.feature_store import feature_store

                        fdf = feature_store.load_historical(symbol, "day")
                        if not fdf.is_empty() and "close" in fdf.columns:
                            dc = (
                                "date"
                                if "date" in fdf.columns
                                else ("ts" if "ts" in fdf.columns else None)
                            )
                            if dc:
                                f2 = fdf.with_columns(
                                    pl.col(dc)
                                    .cast(pl.Utf8)
                                    .str.replace(r"[T ].*$", "")
                                    .str.slice(0, 10)
                                    .alias("_d")
                                ).sort("_d")

                                if str(f2["_d"][-1]) < target_date:
                                    hit = f2.head(0)
                                elif resolve_mode == "last_session_on_or_before":
                                    hit = f2.filter(pl.col("_d") <= target_date).tail(1)
                                else:
                                    hit = f2.filter(pl.col("_d") == target_date)

                                if not hit.is_empty():
                                    actual_price = float(hit["close"][-1])
                    except Exception as e:
                        logger.debug(f"feature fallback resolve {symbol}: {e}")

                if actual_price is None:
                    continue

                actual_dir = (
                    "UP"
                    if actual_price > start_price * 1.001
                    else ("DOWN" if actual_price < start_price * 0.999 else "SIDEWAYS")
                )
                is_correct = 1 if actual_dir == predicted_direction else 0
                error_pct = (
                    round(
                        ((actual_price - predicted_target) / predicted_target) * 100.0,
                        2,
                    )
                    if predicted_target
                    else 0.0
                )

                conn.execute(
                    """UPDATE swing_audits SET
                       actual_price=?, actual_direction=?, error_pct=?,
                       directional_correct=?, status='RESOLVED', resolved_at=?
                       WHERE id=?""",
                    (
                        actual_price,
                        actual_dir,
                        error_pct,
                        is_correct,
                        datetime.utcnow().isoformat(),
                        int(row["id"]),
                    ),
                )
                resolved_count += 1
                if is_correct:
                    correct_count += 1

            conn.commit()
        finally:
            conn.close()

        self.export_pivoted_csv()
        result = {
            "resolved": resolved_count,
            "stale_closed": stale_closed,
            "directional_accuracy_pct": round(
                (correct_count / resolved_count * 100.0), 2
            )
            if resolved_count > 0
            else 0.0,
            "resolve_mode": resolve_mode,
        }
        logger.info(f"Audit resolve: {result}")
        return result

    def get_audit_summary(self) -> dict:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        horizons = [1, 3, 7, 14, 30]
        stats = {}

        for h in horizons:
            row = conn.execute(
                """SELECT COUNT(*) as total, 
                          SUM(CASE WHEN directional_correct = 1 THEN 1 ELSE 0 END) as correct,
                          AVG(ABS(error_pct)) as mae_pct
                   FROM swing_audits WHERE horizon_days=? AND status='RESOLVED'""",
                (h,),
            ).fetchone()

            tot = row["total"] or 0
            corr = row["correct"] or 0
            stats[f"T+{h}d"] = {
                "horizon_days": h,
                "total_resolved": tot,
                "directional_accuracy_pct": round((corr / tot * 100), 2)
                if tot > 0
                else 0.0,
                "avg_error_pct": round(row["mae_pct"] or 0.0, 2),
            }

        conn.close()
        return stats

    def get_pivoted_forecasts(self, limit: int = 50) -> list[dict]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """SELECT DISTINCT prediction_date, symbol, start_price 
               FROM swing_audits ORDER BY id DESC LIMIT ?""",
            (limit,),
        ).fetchall()

        result = []
        for r in rows:
            p_date, sym, start_p = r["prediction_date"], r["symbol"], r["start_price"]
            h_rows = conn.execute(
                "SELECT * FROM swing_audits WHERE prediction_date=? AND symbol=?",
                (p_date, sym),
            ).fetchall()

            h_dict = {}
            for hr in h_rows:
                hd = hr["horizon_days"]
                h_dict[f"T+{hd}d"] = {
                    "target_date": hr["target_date"],
                    "pred_dir": hr["predicted_direction"],
                    "target": hr["predicted_target"],
                    "actual": hr["actual_price"],
                    "actual_dir": hr["actual_direction"],
                    "status": hr["status"],
                    "correct": hr["directional_correct"],
                    "error_pct": hr["error_pct"],
                }

            result.append(
                {
                    "prediction_date": p_date,
                    "symbol": sym,
                    "start_price": start_p,
                    "horizons": h_dict,
                }
            )

        conn.close()
        return result

    def export_pivoted_csv(self) -> str:
        pivoted = self.get_pivoted_forecasts(limit=500)
        if not pivoted:
            return str(self.csv_export_path)

        with open(self.csv_export_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "Prediction Date",
                    "Symbol",
                    "Start Price",
                    "T+1 Target",
                    "T+1 Actual",
                    "T+1 Status",
                    "T+3 Target",
                    "T+3 Actual",
                    "T+3 Status",
                    "T+7 Target",
                    "T+7 Actual",
                    "T+7 Status",
                    "T+14 Target",
                    "T+14 Actual",
                    "T+14 Status",
                    "T+30 Target",
                    "T+30 Actual",
                    "T+30 Status",
                ]
            )

            for row in pivoted:
                hz = row["horizons"]

                def get_h(key):
                    h = hz.get(key, {})
                    return [
                        h.get("target", ""),
                        h.get("actual", ""),
                        h.get("status", "PENDING"),
                    ]

                writer.writerow(
                    [
                        row["prediction_date"],
                        row["symbol"],
                        row["start_price"],
                        *get_h("T+1d"),
                        *get_h("T+3d"),
                        *get_h("T+7d"),
                        *get_h("T+14d"),
                        *get_h("T+30d"),
                    ]
                )

        return str(self.csv_export_path)


prediction_auditor = PredictionAuditor()
