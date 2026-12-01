# scripts/_news_tg_count.py
import sqlite3

c = sqlite3.connect("D:/tradox/data/news.db")
print(
    "telegram raw",
    c.execute("select count(1) from raw_news where source='telegram'").fetchone(),
)
print(
    "by source",
    c.execute("select source,count(1) from raw_news group by source").fetchall(),
)
