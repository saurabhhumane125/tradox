# backend/app/data_engine/broker/upstox_auth.py

import json
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class UpstoxAuth:
    BASE_URL = "https://api.upstox.com/v2"
    AUTH_URL = "https://api.upstox.com/v2/login/authorization/dialog"
    TOKEN_URL = "https://api.upstox.com/v2/login/authorization/token"

    def __init__(self):
        self.settings = get_settings()
        self._access_token: Optional[str] = None
        self._token_expiry: Optional[str] = None
        self._token_cache_path = (
            Path(self.settings.data_cache_path) / "upstox_token.json"
        )

    def get_login_url(self) -> str:
        params = {
            "client_id": self.settings.upstox_api_key,
            "redirect_uri": self.settings.upstox_redirect_uri,
            "response_type": "code",
        }
        url = f"{self.AUTH_URL}?{urlencode(params)}"
        logger.info("Login URL generated")
        return url

    async def exchange_code_for_token(self, auth_code: str) -> bool:
        """Exchange authorization code for access token."""
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.TOKEN_URL,
                    data={
                        "code": auth_code,
                        "client_id": self.settings.upstox_api_key,
                        "client_secret": self.settings.upstox_api_secret,
                        "redirect_uri": self.settings.upstox_redirect_uri,
                        "grant_type": "authorization_code",
                    },
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Accept": "application/json",
                    },
                )
                response.raise_for_status()
                token_data = response.json()

            self._access_token = token_data.get("access_token")
            self._token_expiry = datetime.now().strftime("%Y-%m-%d")
            self._save_token_to_cache(token_data)

            logger.info("Access token obtained successfully")
            return True

        except Exception as e:
            logger.error(f"Token exchange failed: {e}")
            return False

    def _save_token_to_cache(self, token_data: dict):
        self._token_cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_data = {
            "access_token": token_data.get("access_token"),
            "date": datetime.now().strftime("%Y-%m-%d"),
            "expires_in": token_data.get("expires_in", 86400),
        }
        with open(self._token_cache_path, "w") as f:
            json.dump(cache_data, f)
        logger.debug("Token saved to cache")

    def load_token_from_cache(self) -> bool:
        """Load token from cache if valid for today."""
        if not self._token_cache_path.exists():
            logger.info("No cached token found")
            return False

        try:
            with open(self._token_cache_path, "r") as f:
                cache_data = json.load(f)

            cached_date = cache_data.get("date", "")
            today = datetime.now().strftime("%Y-%m-%d")

            if cached_date == today:
                self._access_token = cache_data.get("access_token")
                self._token_expiry = cached_date
                logger.info("Valid token loaded from cache")
                return True
            else:
                logger.info("Cached token is from previous day, need refresh")
                return False

        except Exception as e:
            logger.error(f"Error loading cached token: {e}")
            return False

    def get_access_token(self) -> Optional[str]:
        return self._access_token

    def is_token_valid(self) -> bool:
        if not self._access_token:
            return False
        today = datetime.now().strftime("%Y-%m-%d")
        return self._token_expiry == today

    def get_auth_headers(self) -> dict:
        if not self._access_token:
            raise ValueError(
                "No access token available. Please authenticate via /auth/upstox/login"
            )
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json",
        }


# Singleton
upstox_auth = UpstoxAuth()
