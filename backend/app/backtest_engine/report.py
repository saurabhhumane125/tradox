import json
from datetime import datetime

from app.backtest_engine.config import get_backtest_config


class BacktestReport:
    def __init__(self):
        self.cfg = get_backtest_config()

    def save_json(self, request: dict, result: dict) -> str:
        output_dir = self.cfg.output_dir()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = (
            output_dir
            / f"backtest_{request['symbol']}_{request['timeframe']}_{ts}.json"
        )
        payload = {
            "request": request,
            "result": result,
            "generated_at": datetime.now().isoformat(),
        }
        with open(path, "w") as f:
            json.dump(payload, f, indent=2, default=str)
        return str(path)
