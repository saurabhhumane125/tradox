from app.core.config import get_settings


def is_dev() -> bool:
    return get_settings().env.lower() == "development"


def is_prod() -> bool:
    return get_settings().env.lower() == "production"
