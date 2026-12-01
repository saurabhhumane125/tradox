import sqlite3
from pathlib import Path

db = Path("D:/tradox/mlflow/mlflow.db")
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row

query = """
    SELECT r.run_uuid, p.value as timeframe, m.key, m.value as val
    FROM runs r
    JOIN params p ON r.run_uuid = p.run_uuid AND p.key = 'timeframe'
    JOIN metrics m ON r.run_uuid = m.run_uuid
    ORDER BY r.start_time DESC
"""

rows = con.execute(query).fetchall()
con.close()

runs = {}
for r in rows:
    rid = r["run_uuid"]
    if rid not in runs:
        runs[rid] = {"tf": r["timeframe"], "metrics": {}}
    runs[rid]["metrics"][r["key"]] = round(float(r["val"]), 4)

for rid, data in list(runs.items())[:5]:
    print(f"Timeframe: {data['tf']} -> Metrics: {data['metrics']}")
