import sqlite3
from pathlib import Path

db = Path("D:/tradox/data/predictions_audit.db")
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row

symbols = [
    "RELIANCE",
    "DRREDDY",
    "BERGEPAINT",
    "COLPAL",
    "CANBK",
    "TITAN",
    "ADANIPOWER",
    "LT",
    "ONGC",
    "TCS",
]

placeholders = ",".join(["?"] * len(symbols))
query = f"""
    SELECT symbol, horizon_days, prediction_date, target_date,
           start_price, predicted_direction, predicted_target,
           actual_price, actual_direction, error_pct, directional_correct
    FROM swing_audits
    WHERE status='RESOLVED' AND symbol IN ({placeholders})
    GROUP BY symbol, horizon_days
    ORDER BY id DESC
"""

rows = con.execute(query, symbols).fetchall()
con.close()

print(f"Found {len(rows)} sample audit rows:")
for r in rows:
    print(dict(r))
