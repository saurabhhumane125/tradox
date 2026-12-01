from functools import lru_cache
from pathlib import Path

from app.core.config import load_yaml_config


class ModelConfig:
    def __init__(self):
        self.cfg = load_yaml_config("model_config.yaml")

    def raw(self) -> dict:
        return self.cfg

    def feature_dir(self) -> Path:
        return Path(self.cfg["data"]["feature_dir"])

    def dataset_dir(self) -> Path:
        return Path(self.cfg["artifacts"]["dataset_dir"])

    def reports_dir(self) -> Path:
        return Path(self.cfg["artifacts"]["reports_dir"])

    def allowed_timeframes(self) -> list[str]:
        return self.cfg["data"]["allowed_timeframes"]

    def min_rows_per_symbol(self) -> int:
        return int(self.cfg["data"]["min_rows_per_symbol"])

    def skip_missing_symbols(self) -> bool:
        return bool(self.cfg["data"]["skip_missing_symbols"])

    def require_warmup_ready(self) -> bool:
        return bool(self.cfg["data"]["require_warmup_ready"])

    def timestamp_column(self) -> str:
        return self.cfg["training"]["timestamp_column"]

    def sort_column(self) -> str:
        return self.cfg["training"]["sort_column"]

    def feature_drop(self) -> list[str]:
        return list(dict.fromkeys(self.cfg["training"]["feature_drop"] + ["target_end_ts"]))

    def n_splits(self) -> int:
        return int(self.cfg["training"]["validation"]["n_splits"])

    def min_train_rows(self) -> int:
        return int(self.cfg["training"]["validation"]["min_train_rows"])

    def label_map(self) -> dict[str, int]:
        return self.cfg["targets"]["labels"]

    def target_profile(self, timeframe: str) -> dict:
        if timeframe == "day":
            return self.cfg["targets"]["swing"]
        return self.cfg["targets"]["intraday"]


@lru_cache()
def get_model_config() -> ModelConfig:
    cfg = ModelConfig()
    cfg.dataset_dir().mkdir(parents=True, exist_ok=True)
    cfg.reports_dir().mkdir(parents=True, exist_ok=True)
    return cfg
