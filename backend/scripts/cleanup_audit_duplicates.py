# Save as backend/scripts/cleanup_audit_duplicates.py
import sqlite3
from pathlib import Path

db_path = Path("D:/tradox/data/predictions_audit.db")
conn = sqlite3.connect(db_path)

# Keep only the latest row per (prediction_date, symbol, horizon_days)
before = conn.execute("SELECT COUNT(*) FROM swing_audits").fetchone()[0]

conn.execute("""
    DELETE FROM swing_audits WHERE id NOT IN (
        SELECT MAX(id) FROM swing_audits
        GROUP BY prediction_date, symbol, horizon_days
    )
""")
conn.commit()

after = conn.execute("SELECT COUNT(*) FROM swing_audits").fetchone()[0]
print(f"Cleaned: {before} → {after} rows ({before - after} duplicates removed)")
conn.close()
