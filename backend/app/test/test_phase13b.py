import requests

BASE = "http://127.0.0.1:8000"


def t(name, method, url):
    try:
        r = requests.request(method, f"{BASE}{url}", timeout=45)
        print(f"[{r.status_code}] {name}")
        print(f"       -> {str(r.json())[:280]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")


# Trigger 2 fetches
t("fetch NIFTY", "POST", "/options/fetch/NIFTY?kind=index")
t("fetch RELIANCE", "POST", "/options/fetch/RELIANCE?kind=stock")
t("latest NIFTY", "GET", "/options/latest/NIFTY")
t("latest RELIANCE", "GET", "/options/latest/RELIANCE")
t("daily NIFTY", "GET", "/options/daily/NIFTY?days=10")
t("all latest", "GET", "/options/all-latest")
t("signal NIFTY", "GET", "/options/signal/NIFTY")
