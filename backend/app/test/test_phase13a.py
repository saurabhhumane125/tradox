import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url):
    try:
        r = requests.request(method, f"{BASE}{url}", timeout=30)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:300]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("fetch now", "POST", "/fii-dii/fetch/now")
t("latest", "GET", "/fii-dii/latest")
t("history 10", "GET", "/fii-dii/history?days=10")
t("features 10", "GET", "/fii-dii/features?days=10")
