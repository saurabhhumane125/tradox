import sqlite3
c = sqlite3.connect(r"D:/tradox/data/news.db")
print("by_source", c.execute("select source, count(1) from raw_news group by source").fetchall())
print("telegram", c.execute("select count(1) from raw_news where source='telegram'").fetchone())
print("sample_tg", c.execute("select title, created_at from raw_news where source='telegram' order by created_at desc limit 5").fetchall())
c.close()
