import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url, body=None):
    try:
        r = requests.request(method, f"{BASE}{url}", json=body, timeout=600)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:260]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("retrain status", "GET", "/monitoring/retrain/status")
# WARNING: this actually trains all 5 timeframes locally — can take minutes
t("retrain day", "POST", "/monitoring/retrain/run", ["day"])
t("retrain status2", "GET", "/monitoring/retrain/status")
