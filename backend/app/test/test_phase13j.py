import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url):
    try:
        r = requests.request(method, f"{BASE}{url}", timeout=60)
        print(f"[{r.status_code}] {name}")
        print(
            f"       -> {str(r.json() if 'json' in r.headers.get('content-type', '') else r.text[:120])[:280]}"
        )
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


t("tax manual", "GET", "/reports/tax/manual")
t("tax agent", "GET", "/reports/tax/agent")
t("weekly generate", "POST", "/reports/weekly/generate")
t("weekly latest", "GET", "/reports/weekly/latest")
