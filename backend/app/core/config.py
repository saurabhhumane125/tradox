# backend/app/core/config.py

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="D:/tradox/.env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Environment
    env: str = Field(default="development")

    # Upstox
    upstox_api_key: str = Field(default="")
    upstox_api_secret: str = Field(default="")
    upstox_redirect_uri: str = Field(
        default="http://127.0.0.1:8000/auth/upstox/callback"
    )

    # LLM APIs (single + multi-key support)
    groq_api_key: str = Field(default="")
    groq_api_keys: str = Field(default="")  # comma-separated
    together_api_key: str = Field(default="")
    google_ai_api_key: str = Field(default="")

    # Telegram
    telegram_api_id: str = Field(default="")
    telegram_api_hash: str = Field(default="")
    telegram_phone: str = Field(default="")
    telegram_session_string: str = Field(default="")

    # Paper Trading
    paper_trade_capital: float = Field(default=100000.0)

    # Logging
    log_level: str = Field(default="INFO")
    log_dir: str = Field(default="D:/tradox/logs")

    # Database
    sqlite_db_path: str = Field(default="D:/tradox/data/tradox.db")

    # Data paths
    data_raw_path: str = Field(default="D:/tradox/data/raw")
    data_processed_path: str = Field(default="D:/tradox/data/processed")
    data_cache_path: str = Field(default="D:/tradox/data/cache")
    configs_path: str = Field(default="D:/tradox/configs")

    # --------------------------
    # Helpers
    # --------------------------

    def get_groq_api_keys(self) -> list[str]:
        """
        Supports:
        GROQ_API_KEYS=key1,key2,key3
        or fallback to single GROQ_API_KEY
        """
        keys = [k.strip() for k in self.groq_api_keys.split(",") if k.strip()]
        if not keys and self.groq_api_key.strip():
            keys = [self.groq_api_key.strip()]
        return keys

    def ensure_paths(self) -> None:
        """Ensure required directories exist."""
        Path(self.log_dir).mkdir(parents=True, exist_ok=True)
        Path(self.data_raw_path).mkdir(parents=True, exist_ok=True)
        Path(self.data_processed_path).mkdir(parents=True, exist_ok=True)
        Path(self.data_cache_path).mkdir(parents=True, exist_ok=True)


def get_google_ai_api_keys(self) -> list[str]:
    raw_keys = str(getattr(self, "google_ai_api_keys", "") or "")
    keys = [k.strip() for k in raw_keys.split(",") if k.strip()]
    single_key = str(getattr(self, "google_ai_api_key", "") or "")
    if not keys and single_key.strip():
        keys = [single_key.strip()]
    return keys


@lru_cache()
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_paths()
    return settings


def load_yaml_config(filename: str) -> dict[str, Any]:
    settings = get_settings()
    config_path = Path(settings.configs_path) / filename
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_stocks_config() -> dict[str, Any]:
    return load_yaml_config("stocks.yaml")


def get_data_config() -> dict[str, Any]:
    return load_yaml_config("data_config.yaml")
