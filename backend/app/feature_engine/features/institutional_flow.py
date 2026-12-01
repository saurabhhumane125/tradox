import pandas as pd

from app.core.logger import setup_logger
from app.data_engine.storage.fii_dii_store import fii_dii_store

logger = setup_logger(__name__)


class InstitutionalFlowFeatures:
    """
    Adds FII/DII rolling flow features per candle.
    All values in ₹Cr (crores). Same value applied to all intraday candles for that trading day.
    """

    WINDOWS = [1, 3, 5, 10, 20]

    def _load_history_df(self, days: int = 400) -> pd.DataFrame:
        rows = fii_dii_store.get_history(days=days)
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date").reset_index(drop=True)
        return df

    def _rolling(self, df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df
        for col in [
            "fii_cash_net",
            "dii_cash_net",
            "fii_fno_index_net",
            "fii_fno_stock_net",
        ]:
            for w in self.WINDOWS:
                df[f"{col}_r{w}"] = df[col].rolling(w, min_periods=1).sum()
        # divergence
        df["fii_dii_divergence"] = df["fii_cash_net"] - df["dii_cash_net"]
        df["fii_dii_div_r5"] = df["fii_dii_divergence"].rolling(5, min_periods=1).sum()
        # signs / streaks
        df["fii_buy_streak"] = (
            (df["fii_cash_net"] > 0)
            .astype(int)
            .groupby((df["fii_cash_net"] <= 0).cumsum())
            .cumsum()
        )
        df["dii_buy_streak"] = (
            (df["dii_cash_net"] > 0)
            .astype(int)
            .groupby((df["dii_cash_net"] <= 0).cumsum())
            .cumsum()
        )
        return df

    def get_features_df(self, days: int = 400) -> pd.DataFrame:
        df = self._load_history_df(days=days)
        if df.empty:
            return df
        return self._rolling(df)

    def enrich_candle_frame(
        self, candles: pd.DataFrame, ts_col: str = "ts"
    ) -> pd.DataFrame:
        """
        Left-join FII/DII features onto per-candle frame by trading date.
        Uses previous day's flow (T-1) to avoid look-ahead.
        """
        if candles.empty:
            return candles
        flow = self.get_features_df()
        if flow.empty:
            return candles
        # shift by 1 day → T-1 flow available at market open of T
        feat_cols = [c for c in flow.columns if c not in ("date", "raw_json")]
        flow_shift = flow.copy()
        flow_shift[feat_cols] = flow[feat_cols].shift(1)
        flow_shift = flow_shift.dropna(subset=feat_cols, how="all")
        flow_shift["trade_date"] = flow_shift["date"].dt.date

        c = candles.copy()
        c["trade_date"] = pd.to_datetime(c[ts_col]).dt.date
        merged = c.merge(flow_shift.drop(columns=["date"]), on="trade_date", how="left")
        merged = merged.drop(columns=["trade_date"])
        return merged

    def latest_signal(self) -> dict:
        """Quick summary signal for strategy layer (independent of model)."""
        row = fii_dii_store.get_latest()
        if not row:
            return {"available": False}
        fii = float(row.get("fii_cash_net") or 0)
        dii = float(row.get("dii_cash_net") or 0)
        signal = "NEUTRAL"
        if fii > 500 and dii > 0:
            signal = "STRONG_BULL"
        elif fii > 200:
            signal = "BULL"
        elif fii < -500 and dii < 0:
            signal = "STRONG_BEAR"
        elif fii < -200:
            signal = "BEAR"
        elif fii < 0 < dii:
            signal = "DII_DEFENDING"
        elif fii > 0 > dii:
            signal = "FII_LEADING"
        return {
            "available": True,
            "date": row["date"],
            "fii_net_cr": round(fii, 1),
            "dii_net_cr": round(dii, 1),
            "signal": signal,
        }

    def enrich_polars(self, df, ts_col: str | None = None):
        """
        Polars: joins FII/DII rolling features by trading date.
        Auto-detects timestamp col: datetime | date | ts.
        """
        import polars as pl

        if df.is_empty():
            return df
        if ts_col is None:
            for c in ("datetime", "date", "ts"):
                if c in df.columns:
                    ts_col = c
                    break
        if ts_col is None or ts_col not in df.columns:
            return df

        flow_pd = self.get_features_df()
        if flow_pd.empty:
            return df

        feat_cols = [c for c in flow_pd.columns if c not in ("date", "raw_json")]
        flow_use = flow_pd.copy()
        if len(flow_use) >= 20:
            flow_use[feat_cols] = flow_use[feat_cols].shift(1)
            flow_use = flow_use.dropna(subset=feat_cols, how="all")
        flow_use["trade_date"] = flow_use["date"].dt.date.astype(str)
        flow_use = flow_use.drop(columns=["date"])
        flow_pl = pl.from_pandas(flow_use)

        out = df.with_columns(
            pl.col(ts_col)
            .cast(pl.Datetime, strict=False)
            .dt.date()
            .cast(pl.Utf8)
            .alias("trade_date")
        )
        out = out.join(flow_pl, on="trade_date", how="left").drop("trade_date")
        return out


institutional_flow = InstitutionalFlowFeatures()
