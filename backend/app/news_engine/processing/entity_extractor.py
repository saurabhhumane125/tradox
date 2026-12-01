from __future__ import annotations

import re

from app.core.config import get_stocks_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class EntityExtractor:
    def __init__(self):
        stocks = get_stocks_config()["universe"]["stocks"]

        self.symbols: set[str] = set()
        self.company_names: list[tuple[str, str]] = []

        for stock in stocks:
            symbol = str(stock["symbol"]).strip().upper()
            name = str(stock["name"]).strip().upper()

            if not symbol or not name:
                continue

            self.symbols.add(symbol)
            self.company_names.append((name, symbol))

        self.company_names.sort(
            key=lambda item: len(item[0]),
            reverse=True,
        )

    def extract(self, text: str) -> list[str]:
        if not text:
            return []

        text_upper = str(text).upper()
        found: set[str] = set()

        # Exact stock-symbol matching.
        for symbol in self.symbols:
            if re.search(
                rf"(?<![A-Z0-9]){re.escape(symbol)}(?![A-Z0-9])",
                text_upper,
            ):
                found.add(symbol)

        # Full company-name matching.
        for name, symbol in self.company_names:
            if re.search(
                rf"(?<![A-Z0-9]){re.escape(name)}(?![A-Z0-9])",
                text_upper,
            ):
                found.add(symbol)

        return sorted(found)


entity_extractor = EntityExtractor()
