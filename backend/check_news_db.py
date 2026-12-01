import sqlite3

conn = sqlite3.connect("D:/tradox/data/news.db")
print(
    "Raw today:",
    conn.execute(
        "SELECT count(*) FROM raw_news WHERE published_at >= date('now', 'start of day')"
    ).fetchone()[0],
)
print(
    "Processed today:",
    conn.execute(
        "SELECT count(*) FROM processed_news WHERE published_at >= date('now', 'start of day')"
    ).fetchone()[0],
)
print(
    "Unprocessed raw total:",
    conn.execute(
        "SELECT count(*) FROM raw_news WHERE raw_id NOT IN (SELECT raw_id FROM processed_news)"
    ).fetchone()[0],
)
print("\nLatest 3 raw:")
for r in conn.execute(
    "SELECT title, published_at FROM raw_news ORDER BY published_at DESC LIMIT 3"
):
    print(" ", r)
print("\nLatest 3 processed:")
for r in conn.execute(
    "SELECT title, published_at, symbols FROM processed_news ORDER BY published_at DESC LIMIT 3"
):
    print(" ", r)
