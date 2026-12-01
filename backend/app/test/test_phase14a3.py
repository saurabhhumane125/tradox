import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url, body=None, files=None):
    try:
        if files:
            r = requests.request(method, f"{BASE}{url}", files=files, timeout=180)
        else:
            r = requests.request(method, f"{BASE}{url}", json=body, timeout=180)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:300]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("settings", "GET", "/assistant/settings")
t("pending confs", "GET", "/assistant/confirmations/pending")
# Trigger destructive tool via chat → should create confirmation, not execute
t(
    "chat: buy",
    "POST",
    "/assistant/chat",
    {"message": "Buy 5 shares of TCS on manual portfolio with market order"},
)
t("pending after", "GET", "/assistant/confirmations/pending")
# NOTE: real Approve requires cid from prev response — do manually in browser
