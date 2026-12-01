import asyncio

from app.news_engine.sources.nse_scraper import NSEScraper
from app.news_engine.sources.reddit_collector import RedditCollector
from app.news_engine.sources.rss_collector import RSSCollector


async def main():
    rss = RSSCollector()
    reddit = RedditCollector()
    nse = NSEScraper()

    rss_news = await rss.collect_all()
    print(f"RSS: {len(rss_news)} new articles")

    reddit_news = await reddit.collect_all()
    print(f"Reddit: {len(reddit_news)} new posts")

    nse_news = await nse.fetch()
    print(f"NSE: {len(nse_news)} announcements")

    total = rss_news + reddit_news + nse_news
    print(f"Total new: {len(total)}")
    if total:
        print(f"Sample: {total[0].title[:80]}")


if __name__ == "__main__":
    asyncio.run(main())
