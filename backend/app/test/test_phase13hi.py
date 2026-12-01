import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url, body=None):
    try:
        r = requests.request(method, f"{BASE}{url}", json=body, timeout=120)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:280]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("fetch events", "POST", "/events/fetch/now")
t("upcoming", "GET", "/events/upcoming?days=30")
t("symbol RELIANCE", "GET", "/events/symbol/RELIANCE?to_days=15")
t("context TCS", "GET", "/events/context/TCS?sector=IT")

t("fetch sector", "POST", "/sector/fetch/now")
t("latest sector", "GET", "/sector/latest")
t("score Banking", "GET", "/sector/score/Banking")

t("agent run-once", "POST", "/agent/run-once")
