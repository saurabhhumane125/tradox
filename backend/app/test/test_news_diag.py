import asyncio

import feedparser
import httpx

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


async def test_nse():
    print("--- TESTING NSE ---")
    async with httpx.AsyncClient(
        headers=headers, follow_redirects=True, timeout=15
    ) as client:
        # Step 1: Visit main page to get session cookies
        await client.get("https://www.nseindia.com/")
        # Step 2: Make the API call with cookies
        r = await client.get(
            "https://www.nseindia.com/api/corporate-announcements",
            params={"index": "equities"},
            headers={"Referer": "https://www.nseindia.com/"},
        )
        print(f"Status: {r.status_code}")
        print(f"Content-Type: {r.headers.get('content-type', '')}")
        print(f"Body snippet: {r.text[:300]}")


async def test_bse():
    print("\n--- TESTING BSE ---")
    async with httpx.AsyncClient(
        headers=headers, follow_redirects=True, timeout=15
    ) as client:
        await client.get("https://www.bseindia.com/corporates/ann.aspx")
        r = await client.get(
            "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w",
            params={
                "pageno": 1,
                "strCat": -1,
                "strPrevDate": "",
                "strToDate": "",
                "strScrip": "",
                "strSearch": "P",
                "strType": "C",
                "subcategory": "",
            },
            headers={"Referer": "https://www.bseindia.com/"},
        )
        print(f"Status: {r.status_code}")
        print(f"Body snippet: {r.text[:300]}")


async def test_sebi():
    print("\n--- TESTING SEBI ---")
    async with httpx.AsyncClient(
        headers=headers, follow_redirects=True, timeout=15
    ) as client:
        r = await client.get("https://www.sebi.gov.in/sebirss.xml")
        print(f"Status: {r.status_code}")
        d = feedparser.parse(r.content)
        print(f"Parsed entries: {len(d.entries)}")
        if d.entries:
            print(f"First Entry Keys: {list(d.entries[0].keys())}")
            print(f"First Entry Title: {d.entries[0].get('title', '')}")


async def test_rbi():
    print("\n--- TESTING RBI ---")
    urls = [
        "https://www.rbi.org.in/pressreleasesfull_rss.xml",
        "https://www.rbi.org.in/pressrelease_rss.xml",
        "https://rbi.org.in/pressrelease_rss.xml",
        "https://www.rbi.org.in/Scripts/BS_PressReleaseRss.aspx",
    ]
    async with httpx.AsyncClient(
        headers=headers, follow_redirects=True, timeout=10
    ) as client:
        for u in urls:
            try:
                r = await client.get(u)
                print(f"{u} -> Status: {r.status_code} | Length: {len(r.content)}")
            except Exception as e:
                print(f"{u} -> Error: {e}")


async def main():
    await test_nse()
    await test_bse()
    await test_sebi()
    await test_rbi()


if __name__ == "__main__":
    asyncio.run(main())
