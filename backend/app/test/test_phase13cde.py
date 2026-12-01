import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url, body=None):
    try:
        r = requests.request(method, f"{BASE}{url}", json=body, timeout=90)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:300]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


# quick sanity — run agent once, observe decisions
t("agent run-once", "POST", "/agent/run-once")
t("agent decisions", "GET", "/agent/decisions?limit=5")
