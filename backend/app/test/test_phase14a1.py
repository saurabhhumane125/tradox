import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url, body=None):
    try:
        r = requests.request(method, f"{BASE}{url}", json=body, timeout=120)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:400]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("assistant health", "GET", "/assistant/health")
t("new session", "POST", "/assistant/session/new")
t(
    "chat: universe",
    "POST",
    "/assistant/chat",
    {"message": "How many stocks are we tracking?"},
)
t(
    "chat: fii-dii",
    "POST",
    "/assistant/chat",
    {"message": "What is FII activity today?"},
)
t(
    "chat: portfolio",
    "POST",
    "/assistant/chat",
    {"message": "Show my manual portfolio performance"},
)
t(
    "chat: prediction",
    "POST",
    "/assistant/chat",
    {"message": "What is the prediction for RELIANCE on day timeframe?"},
)
