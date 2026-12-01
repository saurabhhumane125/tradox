from abc import ABC, abstractmethod
from typing import Iterable

import polars as pl

from app.core.logger import setup_logger

logger = setup_logger(__name__)


class BaseFeatureCalculator(ABC):
    """
    Base contract for every feature calculator.
    Input  : Polars DataFrame
    Output : Polars DataFrame with appended feature columns
    """

    name: str = "base"
    required_columns: tuple[str, ...] = ("open", "high", "low", "close", "volume")

    def validate_input(self, df: pl.DataFrame) -> None:
        if df.is_empty():
            raise ValueError(f"{self.name}: input dataframe is empty")

        missing = [col for col in self.required_columns if col not in df.columns]
        if missing:
            raise ValueError(f"{self.name}: missing required columns {missing}")

    @abstractmethod
    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        """Append features and return updated dataframe."""
        raise NotImplementedError

    def run(self, df: pl.DataFrame) -> pl.DataFrame:
        self.validate_input(df)
        try:
            return self.compute(df)
        except Exception as exc:
            logger.exception(f"Feature calculator failed: {self.name} | {exc}")
            raise

    def feature_columns(self) -> Iterable[str]:
        return []
