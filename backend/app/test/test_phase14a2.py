import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url, body=None):
    try:
        r = requests.request(method, f"{BASE}{url}", json=body, timeout=180)
        ct = r.headers.get("content-type", "")
        out = r.json() if "json" in ct else f"<{len(r.content)} bytes {ct}>"
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(out)[:300]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("rag stats", "GET", "/assistant/rag/stats")
t("rag reindex", "POST", "/assistant/rag/reindex")
t("rag search fii", "GET", "/assistant/rag/search?q=fii sell&k=3")
t("rag search rel", "GET", "/assistant/rag/search?q=reliance news&k=3")
t(
    "chat long query",
    "POST",
    "/assistant/chat",
    {
        "message": "Give me a detailed analysis of my portfolio performance including win rate, drawdown, best and worst trades, and suggest which stocks I should watch based on FII activity and sector rotation for the next week"
    },
)
t("chat local", "POST", "/assistant/chat", {"message": "portfolio status"})
