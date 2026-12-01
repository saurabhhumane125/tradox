import sqlite3
from datetime import datetime, timedelta, timezone

conn = sqlite3.connect("D:/tradox/data/news.db")

print("--- LATEST 5 PROCESSED NEWS ---")
for row in conn.execute(
    "SELECT id, title, published_at, affected_symbols, sentiment_score, impact_level FROM processed_news ORDER BY published_at DESC LIMIT 5"
):
    print("ID:", row[0])
    print("  Title:", row[1][:60])
    print("  PublishedAt:", row[2])
    print("  Symbols:", row[3])
    print("  Impact:", row[5])

now_utc = datetime.now(timezone.utc)
six_hours_ago = (now_utc - timedelta(hours=6)).isoformat()
twenty_four_hours_ago = (now_utc - timedelta(hours=24)).isoformat()

print("\n--- QUERY TIME CHECKS ---")
print("6h cutoff string:", six_hours_ago)
print(
    "Count in last 6h (all):",
    conn.execute(
        "SELECT count(*) FROM processed_news WHERE published_at >= ?", (six_hours_ago,)
    ).fetchone()[0],
)
print(
    "Count in last 6h (with symbols):",
    conn.execute(
        "SELECT count(*) FROM processed_news WHERE published_at >= ? AND affected_symbols IS NOT NULL AND affected_symbols != '[]' AND affected_symbols != ''",
        (six_hours_ago,),
    ).fetchone()[0],
)
print(
    "Count in last 24h (all):",
    conn.execute(
        "SELECT count(*) FROM processed_news WHERE published_at >= ?",
        (twenty_four_hours_ago,),
    ).fetchone()[0],
)
print(
    "Count in last 24h (with symbols):",
    conn.execute(
        "SELECT count(*) FROM processed_news WHERE published_at >= ? AND affected_symbols IS NOT NULL AND affected_symbols != '[]' AND affected_symbols != ''",
        (twenty_four_hours_ago,),
    ).fetchone()[0],
)
