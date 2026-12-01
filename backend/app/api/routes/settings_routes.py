from fastapi import APIRouter

from app.core.config import get_settings, load_yaml_config
from app.core.runtime_mode import is_dev

router = APIRouter()


@router.get("/")
async def get_settings_summary():
    settings = get_settings()
    return {
        "env": settings.env,
        "paper_capital": settings.paper_trade_capital,
        "broker": "upstox",
        "mode": "development" if is_dev() else "production",
    }


@router.get("/data")
async def get_data_config():
    return load_yaml_config("data_config.yaml")


@router.get("/features")
async def get_feature_config():
    return load_yaml_config("feature_config.yaml")


@router.get("/backtest")
async def get_backtest_config():
    return load_yaml_config("backtest_config.yaml")


@router.get("/news")
async def get_news_config():
    cfg = load_yaml_config("news_config.yaml")
    # mask sensitive data
    cfg.pop("telegram", None)
    return cfg
