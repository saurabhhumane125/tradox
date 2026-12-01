"""Reconcile only outcomes written since a specified refresh began.

Preserves original forecasts. Preview by default; --apply backs up affected rows,
returns outcomes lacking daily coverage to pending, then runs the fixed resolver.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.prediction_engine.prediction_auditor import prediction_auditor


async def main(since: str, apply: bool):
    stamp = datetime.fromisoformat(since)
    if stamp.tzinfo is None:
        raise ValueError("--since must include a timezone")
    cutoff = stamp.astimezone(timezone.utc).replace(tzinfo=None).isoformat()
    conn = sqlite3.connect(prediction_auditor.db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM swing_audits WHERE status='RESOLVED' AND resolved_at>=?", (cutoff,)
        ).fetchall()]
    finally:
        conn.close()
    affected = []
    latest_dates = {}
    for row in rows:
        symbol = row["symbol"]
        if symbol not in latest_dates:
            latest_dates[symbol] = await prediction_auditor.sqlite.get_latest_daily_date(symbol)
        latest = latest_dates[symbol]
        if latest is None or str(latest)[:10] < row["target_date"][:10]:
            affected.append(row)
    result = {"since": since, "examined": len(rows), "premature_outcomes": len(affected), "applied": False}
    if apply:
        backup = Path(__file__).resolve().parents[2] / "logs" / f"audit-reconciliation-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        backup.write_text(json.dumps({"result": result, "daily_dates": latest_dates, "original_rows": affected}, indent=2), encoding="utf-8")
        conn = sqlite3.connect(prediction_auditor.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            for row in affected:
                conn.execute("""UPDATE swing_audits SET status='PENDING',actual_price=NULL,
                    actual_direction=NULL,error_pct=NULL,directional_correct=NULL,resolved_at=NULL
                    WHERE id=? AND status='RESOLVED' AND resolved_at=?""", (row["id"], row["resolved_at"]))
            conn.commit()
        finally:
            conn.close()
        result["applied"] = True
        result["backup"] = str(backup)
        result["resolution"] = await prediction_auditor.auto_resolve_matured_predictions()
        result["csv"] = prediction_auditor.export_pivoted_csv()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.since, args.apply))
