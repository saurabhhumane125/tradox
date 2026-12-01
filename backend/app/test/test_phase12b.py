import requests

BASE = "http://127.0.0.1:8000"


def t(name, url):
    try:
        r = requests.get(f"{BASE}{url}", timeout=60)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:220]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("accuracy all", "/monitoring/model/accuracy?hours=168")
t("accuracy day", "/monitoring/model/accuracy/day?hours=168")
t("drift all", "/monitoring/model/drift?symbols_limit=5")
t("drift day", "/monitoring/model/drift/day?symbols_limit=5")
t("monitor state", "/monitoring/model/monitor/state")
