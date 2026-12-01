import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url, body=None):
    try:
        r = requests.request(method, f"{BASE}{url}", json=body, timeout=30)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:280]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("alerts list", "GET", "/assistant/alerts")
t("prefs get", "GET", "/assistant/prefs")
t("prefs update", "POST", "/assistant/prefs", {"risk_profile": "moderate"})
t("watchlist add", "POST", "/assistant/prefs/watchlist/add?symbol=RELIANCE")
t("watchlist add 2", "POST", "/assistant/prefs/watchlist/add?symbol=TCS")
t("prefs after", "GET", "/assistant/prefs")
