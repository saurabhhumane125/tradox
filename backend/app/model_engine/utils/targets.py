import polars as pl

from app.model_engine.utils.model_config import get_model_config


class TargetBuilder:
    def __init__(self):
        self.cfg = get_model_config()

    def add_targets(self, df: pl.DataFrame, timeframe: str) -> pl.DataFrame:
        profile = self.cfg.target_profile(timeframe)
        labels = self.cfg.label_map()

        horizon = int(profile["horizon_bars"])
        threshold = float(profile["direction_threshold"])
        sort_col = self.cfg.sort_column()

        data = df.sort(sort_col).with_columns(
            [
                pl.col("close").shift(-horizon).alias("future_close"),
                pl.col(sort_col).shift(-horizon).alias("target_end_ts"),
            ]
        )

        data = data.with_columns(
            [
                ((pl.col("future_close") / pl.col("close")) - 1.0).alias(
                    "target_return"
                ),
                pl.lit(horizon).alias("target_horizon_bars"),
            ]
        )

        data = data.with_columns(
            [
                pl.when(pl.col("target_return") > threshold)
                .then(pl.lit(labels["up"]))
                .when(pl.col("target_return") < -threshold)
                .then(pl.lit(labels["down"]))
                .otherwise(pl.lit(labels["sideways"]))
                .alias("target_direction")
            ]
        )

        data = data.drop_nulls(["future_close", "target_return", "target_direction"])
        return data
