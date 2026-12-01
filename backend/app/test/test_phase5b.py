import asyncio
import sqlite3

from app.news_engine.news_db import news_db
from app.news_engine.processing.news_processor import NewsProcessor
from app.news_engine.processing.sentiment_local import local_sentiment
from app.news_engine.sources.nse_scraper import NSEScraper
from app.news_engine.sources.rss_collector import RSSCollector

print(local_sentiment.analyze("Reliance posts record quarterly profit"))
print(local_sentiment.analyze("Company faces fraud allegations and losses"))


async def main():
    # clear DB for fresh test
    conn = sqlite3.connect(news_db.db_path)
    conn.execute("DELETE FROM raw_news")
    conn.execute("DELETE FROM processed_news")
    conn.execute("DELETE FROM symbol_sentiment")
    conn.commit()
    conn.close()
    print("DB cleared")

    rss = RSSCollector()
    nse = NSEScraper()
    processor = NewsProcessor()

    rss_news = await rss.collect_all()
    nse_news = await nse.fetch()
    all_news = rss_news + nse_news
    print(f"Collected: {len(all_news)}")

    processed = await processor.process_batch(all_news[:5])
    for p in processed:
        print(
            f"[{p.source}] {p.title[:60]} | "
            f"score={p.sentiment_score} | "
            f"symbols={p.affected_symbols} | "
            f"verified={p.verified}"
        )

    sent = news_db.get_symbol_sentiment("RELIANCE")
    print(f"\nRELIANCE sentiment: {sent}")


if __name__ == "__main__":
    asyncio.run(main())
