import json
from pathlib import Path

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class PersonalizationService:
    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")["personalization"]
        self.path = Path(cfg["storage_file"])
        self.defaults = cfg["defaults"]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text(json.dumps(self.defaults, indent=2))

    def load(self) -> dict:
        try:
            return json.loads(self.path.read_text())
        except Exception:
            return dict(self.defaults)

    def save(self, prefs: dict) -> dict:
        merged = {**self.defaults, **self.load(), **(prefs or {})}
        self.path.write_text(json.dumps(merged, indent=2))
        return merged

    def update(self, patch: dict) -> dict:
        cur = self.load()
        cur.update(patch or {})
        self.path.write_text(json.dumps(cur, indent=2))
        return cur

    def watchlist_add(self, symbol: str) -> dict:
        cur = self.load()
        wl = list(cur.get("watchlist") or [])
        s = symbol.upper()
        if s not in wl:
            wl.append(s)
        cur["watchlist"] = wl
        self.path.write_text(json.dumps(cur, indent=2))
        return cur

    def watchlist_remove(self, symbol: str) -> dict:
        cur = self.load()
        wl = [x for x in (cur.get("watchlist") or []) if x.upper() != symbol.upper()]
        cur["watchlist"] = wl
        self.path.write_text(json.dumps(cur, indent=2))
        return cur

    def context_summary(self) -> str:
        p = self.load()
        parts = []
        if p.get("watchlist"):
            parts.append(f"USER_WATCHLIST: {', '.join(p['watchlist'])}")
        if p.get("blacklist_sectors"):
            parts.append(f"USER_AVOIDS_SECTORS: {', '.join(p['blacklist_sectors'])}")
        if p.get("risk_profile"):
            parts.append(f"USER_RISK_PROFILE: {p['risk_profile']}")
        if p.get("preferred_timeframes"):
            parts.append(
                f"USER_PREFERRED_TIMEFRAMES: {', '.join(p['preferred_timeframes'])}"
            )
        return "\n".join(parts) if parts else ""


personalization = PersonalizationService()
