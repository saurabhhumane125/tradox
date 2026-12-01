import calendar
from datetime import date

import polars as pl

from app.core.config import get_data_config
from app.feature_engine.base import BaseFeatureCalculator


class TimeFeatureCalculator(BaseFeatureCalculator):
    name = "time_features"

    def __init__(self):
        data_cfg = get_data_config()
        mh = data_cfg.get("market_hours", {})
        self.open_time = mh.get("open_time", "09:15")
        self.close_time = mh.get("close_time", "15:30")

    def _is_expiry_week(self, d: date) -> bool:
        cal = calendar.monthcalendar(d.year, d.month)
        thursdays = [
            week[calendar.THURSDAY] for week in cal if week[calendar.THURSDAY] != 0
        ]
        last_thursday = max(thursdays)
        return (last_thursday - d.day) >= 0 and (last_thursday - d.day) <= 6

    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        data = df.clone()

        data = data.with_columns(
            [
                pl.col("ts").dt.hour().alias("hour_of_day"),
                pl.col("ts").dt.minute().alias("minute_of_hour"),
                pl.col("ts").dt.weekday().alias("day_of_week"),
                pl.col("ts").dt.month().alias("month_of_year"),
                (((pl.col("ts").dt.day() - 1) // 7) + 1).alias("week_of_month"),
                (pl.col("ts").dt.weekday() == 0).cast(pl.Int8).alias("is_monday"),
                (pl.col("ts").dt.weekday() == 4).cast(pl.Int8).alias("is_friday"),
            ]
        )

        # intraday-only session features
        open_h, open_m = map(int, self.open_time.split(":"))
        close_h, close_m = map(int, self.close_time.split(":"))

        data = data.with_columns(
            [
                (
                    (pl.col("hour_of_day") * 60 + pl.col("minute_of_hour"))
                    - (open_h * 60 + open_m)
                ).alias("minutes_since_open"),
                (
                    (close_h * 60 + close_m)
                    - (pl.col("hour_of_day") * 60 + pl.col("minute_of_hour"))
                ).alias("minutes_to_close"),
            ]
        )

        expiry_flags = [
            1 if self._is_expiry_week(x.date()) else 0 for x in data["ts"].to_list()
        ]
        data = data.with_columns(pl.Series("is_expiry_week", expiry_flags))

        return data
