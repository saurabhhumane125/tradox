import sqlite3

conn = sqlite3.connect("D:/tradox/data/news.db")
print("raw_news columns:", [c[1] for c in conn.execute("PRAGMA table_info(raw_news)")])
print(
    "processed_news columns:",
    [c[1] for c in conn.execute("PRAGMA table_info(processed_news)")],
)

print(
    "\nRaw count since midnight:",
    conn.execute(
        "SELECT count(*) FROM raw_news WHERE published_at >= date('now', 'start of day')"
    ).fetchone()[0],
)
print(
    "Processed count since midnight:",
    conn.execute(
        "SELECT count(*) FROM processed_news WHERE published_at >= date('now', 'start of day')"
    ).fetchone()[0],
)

print("\nRecent 5 processed news published_at:")
for row in conn.execute(
    "SELECT title, published_at, impact_score FROM processed_news ORDER BY published_at DESC LIMIT 5"
):
    print(row)
