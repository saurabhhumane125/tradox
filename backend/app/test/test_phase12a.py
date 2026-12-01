import requests

BASE = "http://127.0.0.1:8000"


def t(name, fn):
    try:
        r = fn()
        print(f"[OK] {name}: {r.status_code}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t(
    "health snapshot",
    lambda: requests.get(f"{BASE}/monitoring/health/snapshot", timeout=10),
)
t(
    "health latest",
    lambda: requests.get(f"{BASE}/monitoring/health/latest?limit=5", timeout=10),
)
t("dq run", lambda: requests.get(f"{BASE}/monitoring/data-quality/run", timeout=15))
t(
    "dq events",
    lambda: requests.get(f"{BASE}/monitoring/data-quality/events?limit=5", timeout=10),
)
t("alerts", lambda: requests.get(f"{BASE}/monitoring/alerts?limit=5", timeout=10))

# emit a test alert then read back
