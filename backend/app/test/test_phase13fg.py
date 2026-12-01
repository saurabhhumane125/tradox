import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url, body=None):
    try:
        r = requests.request(method, f"{BASE}{url}", json=body, timeout=60)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:280]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


# Universe size (should be ~100)
t("universe", "GET", "/data/universe")

# Swing strategy check via agent
t("agent run-once", "POST", "/agent/run-once")

# Latest decisions
t("agent decisions", "GET", "/agent/decisions?limit=10")
