# Prediction readiness — 12 October 2026

Status: research decision support; profitable live performance is unverified.

## Implemented in this pass

- Audit records are first-write-wins per IST day, symbol and calendar horizon. A serialized check/insert preserves the existing SQLite schema and prevents concurrent duplicates. Refreshing a forecast cannot reopen resolved rows or change their targets. Existing legacy records are preserved, not retrospectively certified.
- The stock forecast panel requests `log_audit=false`. The explicit daily refresh job remains responsible for recording forecasts. New records carry `audit_immutable_v1`, the LightGBM version and feature timestamp in the existing models metadata field. Unknown versions remain explicitly unknown.
- Label building records the timestamp of the future close used as ground truth. This timestamp is excluded from model features.
- LightGBM retraining now groups timestamps across stocks and purges training labels whose outcomes overlap validation. It uses one chronological holdout, not full walk-forward evaluation. The reusable walk-forward splitter also purges overlapping labels and returns indices into the original frame.
- Candidate promotion requires the purged validation protocol and improvement over training-majority classification and zero-return regression baselines. Where incumbent improvement is required, both regressors are evaluated on the same holdout rather than comparing scores from unrelated periods. Reports are saved beside candidates. This is an engineering gate, not a profitability test; an incumbent may already have seen that holdout.
- Sequence datasets carry decision and label-maturity timestamps. GRU training uses a chronological purged split across stocks and refuses legacy datasets missing this metadata. Sequence targets now align with the last input bar, matching inference's latest 60-bar window. Existing deployed neural weights are unchanged.
- Swing responses expose feature date, heuristic method, confidence meaning, calendar horizon units and research status. Missing base-model predictions no longer produce apparently valid fused forecasts. Age checks use calendar days; they do not certify NSE session freshness.

## Evidence required before real-trading readiness

1. Train separate horizon targets and compare them against the existing scaled fusion formula on genuinely unseen rolling periods. Preserve current endpoints while introducing versioned candidates. Include all components' actual availability timestamps; present-day news, flows and option data must never be injected into historical decisions.
2. Fit probability calibration on data independent of model fitting and final evaluation. Report reliability curves, log loss/Brier score and sample counts per horizon/regime. The current displayed score must not be interpreted as win probability. [Probability calibration documentation](https://scikit-learn.org/stable/modules/calibration.html).
3. Use an untouched final evaluation interval and rolling validation with label-overlap purging. The new single holdout can still be overfit by repeated candidate selection. [Time-series split documentation](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html).
4. Isolate backtests from live feature caches and use point-in-time models/features. The legacy backtest engine currently rebuilds live cached features and executes decisions at the observed close; its results are not certified out-of-sample performance. Add next-bar execution, gap handling, conservative same-bar stop/target ordering, liquidity constraints and verified instrument/product-specific costs.
5. Accumulate immutable forward paper forecasts and manual execution outcomes after fees/slippage, segmented by model version. Older audit rows may have been overwritten before this change; they cannot establish prospective performance.
6. Verify broker WebSocket delivery end to end, reconnection and stale-price execution rejection. Current session chart polling is every 15 seconds; it does not establish subsecond real-time operation.
7. Add an exchange holiday/session calendar and expected-session freshness checks. A recent chart tick and a current model input are distinct requirements.

## Verification

19 isolated backend tests passed, including concurrent audit immutability, panel grouping, label-overlap purging, original-frame indices, sequence alignment, and promotion comparisons. TypeScript, terminal/chart regression scripts and the production frontend build passed. These checks verify implementation behavior, not trading profitability. Full retraining and prospective evaluation have not been completed by this pass. Dependency pins, existing route files, DB schemas and WAL configuration remain unchanged.

The backend was restarted and the active API returned the new provenance/research metadata. RELIANCE prediction and RELIANCE/TCS five-horizon responses returned HTTP 200. Concurrent health remained responsive (12 ms in one sample), while prediction/forecast responses took roughly 1.2–2.9 seconds during startup activity. This does not satisfy a universal sub-100 ms prediction target. The sampled deployed daily LightGBM version was `20260809_080518`, with completed feature data dated 9 October; a forming 12 October chart candle does not change that model input date.
