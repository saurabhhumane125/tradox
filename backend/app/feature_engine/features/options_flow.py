from datetime import date, datetime
from typing import Optional

from app.core.logger import setup_logger
from app.data_engine.sources.nse_options import nse_options
from app.data_engine.storage.options_store import options_store

logger = setup_logger(__name__)


class OptionsFlowFeatures:
    """
    Parses NSE option chain into structured metrics + daily signal.
    Formulas match institutional trader playbook.
    """

    ATM_RANGE = 3
    PCR_BULL = 1.30
    PCR_BEAR = 0.70

    def _parse_chain(self, data: dict) -> Optional[dict]:
        try:
            records = data.get("records", {})
            underlying = float(records.get("underlyingValue") or 0)
            strikes_data = records.get("data", []) or []
            if not underlying or not strikes_data:
                return None

            all_strikes = sorted(
                {float(x["strikePrice"]) for x in strikes_data if x.get("strikePrice")}
            )
            if not all_strikes:
                return None
            atm = min(all_strikes, key=lambda s: abs(s - underlying))
            atm_idx = all_strikes.index(atm)
            band = all_strikes[
                max(0, atm_idx - self.ATM_RANGE) : atm_idx + self.ATM_RANGE + 1
            ]

            ce_oi_total = pe_oi_total = 0.0
            ce_vol_total = pe_vol_total = 0.0
            ce_oi_chg = pe_oi_chg = 0.0
            notional = 0.0
            atm_iv = None
            iv_skew_ce = iv_skew_pe = None
            per_strike_pain: dict[float, float] = {}
            highest_ce_oi = (0.0, None)
            highest_pe_oi = (0.0, None)

            for row in strikes_data:
                strike = float(row.get("strikePrice") or 0)
                ce = row.get("CE") or {}
                pe = row.get("PE") or {}
                ce_oi = float(ce.get("openInterest") or 0)
                pe_oi = float(pe.get("openInterest") or 0)
                ce_oc = float(ce.get("changeinOpenInterest") or 0)
                pe_oc = float(pe.get("changeinOpenInterest") or 0)
                ce_v = float(ce.get("totalTradedVolume") or 0)
                pe_v = float(pe.get("totalTradedVolume") or 0)

                ce_oi_total += ce_oi
                pe_oi_total += pe_oi
                ce_vol_total += ce_v
                pe_vol_total += pe_v
                ce_oi_chg += ce_oc
                pe_oi_chg += pe_oc
                notional += (ce_v + pe_v) * strike

                if ce_oi > highest_ce_oi[0]:
                    highest_ce_oi = (ce_oi, strike)
                if pe_oi > highest_pe_oi[0]:
                    highest_pe_oi = (pe_oi, strike)

                # Max pain calc: loss to writers if expiry at this strike
                ce_pain = sum(
                    max(0.0, s - strike)
                    * float(
                        next(
                            (
                                r["CE"]["openInterest"]
                                for r in strikes_data
                                if float(r["strikePrice"]) == s and r.get("CE")
                            ),
                            0,
                        )
                        or 0
                    )
                    for s in all_strikes
                )
                pe_pain = sum(
                    max(0.0, strike - s)
                    * float(
                        next(
                            (
                                r["PE"]["openInterest"]
                                for r in strikes_data
                                if float(r["strikePrice"]) == s and r.get("PE")
                            ),
                            0,
                        )
                        or 0
                    )
                    for s in all_strikes
                )
                per_strike_pain[strike] = ce_pain + pe_pain

                if strike == atm:
                    ce_iv = float(ce.get("impliedVolatility") or 0)
                    pe_iv = float(pe.get("impliedVolatility") or 0)
                    if ce_iv or pe_iv:
                        atm_iv = (
                            (ce_iv + pe_iv) / 2
                            if (ce_iv and pe_iv)
                            else (ce_iv or pe_iv)
                        )

                if strike in band:
                    ce_iv = float(ce.get("impliedVolatility") or 0)
                    pe_iv = float(pe.get("impliedVolatility") or 0)
                    if strike < atm and pe_iv:
                        iv_skew_pe = pe_iv
                    if strike > atm and ce_iv:
                        iv_skew_ce = ce_iv

            max_pain = (
                min(per_strike_pain.keys(), key=lambda k: per_strike_pain[k])
                if per_strike_pain
                else None
            )
            pcr_oi = (pe_oi_total / ce_oi_total) if ce_oi_total else None
            pcr_vol = (pe_vol_total / ce_vol_total) if ce_vol_total else None
            iv_skew = None
            if iv_skew_ce and iv_skew_pe:
                iv_skew = round(iv_skew_pe - iv_skew_ce, 2)

            return {
                "spot": underlying,
                "atm_strike": atm,
                "pcr_oi": round(pcr_oi, 3) if pcr_oi else None,
                "pcr_vol": round(pcr_vol, 3) if pcr_vol else None,
                "ce_oi_total": ce_oi_total,
                "pe_oi_total": pe_oi_total,
                "ce_oi_change": ce_oi_chg,
                "pe_oi_change": pe_oi_chg,
                "max_pain": max_pain,
                "support_strike": highest_pe_oi[1],
                "resistance_strike": highest_ce_oi[1],
                "atm_iv": round(atm_iv, 2) if atm_iv else None,
                "iv_skew": iv_skew,
                "notional_cr": round(notional / 1e7, 2),
                "raw_summary": {
                    "band": band,
                    "highest_ce_oi": highest_ce_oi,
                    "highest_pe_oi": highest_pe_oi,
                },
            }
        except Exception as e:
            logger.error(f"parse_chain failed: {e}")
            return None

    def _classify_signal(self, m: dict) -> str:
        pcr = m.get("pcr_oi") or 1.0
        spot = m.get("spot") or 0
        mp = m.get("max_pain") or 0
        ce_c = m.get("ce_oi_change") or 0
        pe_c = m.get("pe_oi_change") or 0

        # Long buildup: price↑ + CE OI↓ or PE OI↑
        # Short buildup: price↑ + CE OI↑
        if pcr >= self.PCR_BULL and pe_c > 0 and pe_c > ce_c:
            return "BULLISH_PUT_WRITING"
        if pcr <= self.PCR_BEAR and ce_c > 0 and ce_c > pe_c:
            return "BEARISH_CALL_WRITING"
        if mp and spot and spot < mp * 0.995:
            return "PULL_UP_TO_MAXPAIN"
        if mp and spot and spot > mp * 1.005:
            return "PULL_DOWN_TO_MAXPAIN"
        if pcr >= self.PCR_BULL:
            return "OVERSOLD_BULLISH"
        if pcr <= self.PCR_BEAR:
            return "OVERBOUGHT_BEARISH"
        return "NEUTRAL"

    def fetch_and_store(self, symbol: str, kind: str = "stock") -> Optional[dict]:
        data = (
            nse_options.fetch_index(symbol)
            if kind == "index"
            else nse_options.fetch_stock(symbol)
        )
        if not data:
            return None
        parsed = self._parse_chain(data)
        if not parsed:
            return None
        now = datetime.now().isoformat(timespec="seconds")
        snap = {"ts": now, "symbol": symbol, "kind": kind, **parsed}
        options_store.insert_snapshot(snap)

        history = options_store.get_daily_history(symbol, days=5)
        trend_pcrs = [h["pcr_oi"] for h in history if h.get("pcr_oi") is not None]
        if trend_pcrs:
            pcr_trend = (
                (parsed["pcr_oi"] - trend_pcrs[-1]) if parsed.get("pcr_oi") else None
            )
        else:
            pcr_trend = None

        spot_vs_mp = None
        if parsed.get("spot") and parsed.get("max_pain"):
            spot_vs_mp = round(
                (parsed["spot"] - parsed["max_pain"]) / parsed["max_pain"] * 100, 3
            )

        signal = self._classify_signal(parsed)

        daily = {
            "date": date.today().isoformat(),
            "symbol": symbol,
            "spot": parsed.get("spot"),
            "pcr_oi": parsed.get("pcr_oi"),
            "pcr_vol": parsed.get("pcr_vol"),
            "pcr_oi_trend_5": round(pcr_trend, 3) if pcr_trend is not None else None,
            "ce_oi_change": parsed.get("ce_oi_change"),
            "pe_oi_change": parsed.get("pe_oi_change"),
            "max_pain": parsed.get("max_pain"),
            "spot_vs_maxpain_pct": spot_vs_mp,
            "support_strike": parsed.get("support_strike"),
            "resistance_strike": parsed.get("resistance_strike"),
            "atm_iv": parsed.get("atm_iv"),
            "iv_skew": parsed.get("iv_skew"),
            "signal": signal,
        }
        options_store.upsert_daily(daily)
        logger.info(
            f"opt {symbol} pcr={parsed.get('pcr_oi')} mp={parsed.get('max_pain')} sig={signal}"
        )
        return daily

    def enrich_polars(self, df, symbol: str, ts_col: str | None = None):
        """Left-join per-symbol daily options metrics onto candle frame."""
        import polars as pl

        if df.is_empty():
            return df
        if ts_col is None:
            for c in ("datetime", "date", "ts"):
                if c in df.columns:
                    ts_col = c
                    break
        if ts_col is None:
            return df
        hist = options_store.get_daily_history(symbol, days=400)
        if not hist:
            return df
        cols_keep = [
            "date",
            "pcr_oi",
            "pcr_vol",
            "pcr_oi_trend_5",
            "ce_oi_change",
            "pe_oi_change",
            "max_pain",
            "spot_vs_maxpain_pct",
            "atm_iv",
            "iv_skew",
        ]
        rows = [{k: h.get(k) for k in cols_keep} for h in hist]
        opt_pl = pl.DataFrame(rows).rename(
            {c: f"opt_{c}" if c != "date" else c for c in cols_keep}
        )

        out = df.with_columns(
            pl.col(ts_col)
            .cast(pl.Datetime, strict=False)
            .dt.date()
            .cast(pl.Utf8)
            .alias("_join_date")
        )
        opt_pl = opt_pl.with_columns(
            pl.col("date").cast(pl.Utf8).alias("_join_date")
        ).drop("date")
        out = out.join(opt_pl, on="_join_date", how="left").drop("_join_date")
        return out

    def latest_signal(self, symbol: str = "NIFTY") -> dict:
        snap = options_store.get_latest_snapshot(symbol)
        if not snap:
            return {"available": False}
        return {
            "available": True,
            "symbol": symbol,
            "ts": snap["ts"],
            "spot": snap.get("spot"),
            "pcr_oi": snap.get("pcr_oi"),
            "max_pain": snap.get("max_pain"),
            "support": snap.get("support_strike"),
            "resistance": snap.get("resistance_strike"),
            "atm_iv": snap.get("atm_iv"),
        }


options_flow = OptionsFlowFeatures()
