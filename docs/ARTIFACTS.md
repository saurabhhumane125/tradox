# Shared historical artifacts

These artifacts come from the local `D:/tradox - Copy` workspace. They are a
historical snapshot, not a live feed and not a claim that the models have been
retrained or independently validated. They can differ from another running
installation at `D:/tradox`.

## Included

- `models/`: the current five timeframe LightGBM classifiers/regressors and
  feature lists, registry metadata, daily BiGRU/BiLSTM weights, and the daily
  GRU ONNX model with its external tensor data. Artifact dates and registry
  metrics are preserved as recorded; registry dates need not match file dates.
- `data/processed/features/`: all existing historical feature parquet files.
  These supply the local feature store and contain OHLCV history as well as
  derived features. Existing target/label columns must not be used as predictors.
- `data/snapshots/daily_candles.csv`: allowlisted symbol/date/OHLCV records.
- `data/snapshots/forecast_audits.csv`: the stored ensemble forecast audits,
  including pending rows and the outcomes that actually exist in this snapshot.
  These are not individual-model ablations or independently verified outcomes.
- `backtests/`: all existing local JSON reports, including losing simulations.
  Parameters and timestamps are retained. Results are historical simulations,
  not live executions or proof of out-of-sample profitability.
- `mlflow/summary/`: run IDs/status/timing, latest model metrics, and allowlisted
  training parameters. User identities, artifact URIs, traces, secrets and the
  raw MLflow database are excluded. These CSVs document experiments; they do not
  restore a functioning MLflow tracking server or the full checkpoint history.
- `data/snapshots/manifest.json`: export time, file sizes, row counts, SHA-256
  hashes and selection notes. The export date is not the market-data date.

## Restore and verify

Install the existing backend requirements, then run from the repository root,
before starting the backend:

```powershell
.\.venv\Scripts\python.exe backend\scripts\restore_shared_snapshot.py --verify-only
.\.venv\Scripts\python.exe backend\scripts\restore_shared_snapshot.py
```

This verifies all manifest hashes, then imports daily candles, intraday OHLCV
from the feature parquet files, and historical audits into fresh local tables.
Existing nonempty tables are skipped rather than merged or overwritten. Only
`tradox.db` and `predictions_audit.db` are touched; account and chat databases
are not included or restored. Use `--data-dir` to choose another destination.
The backend's existing absolute path configuration must match that destination.

The FinBERT `ProsusAI/finbert` distribution is not duplicated: its existing
loader obtains it through Transformers/Hugging Face. Broker access, news,
institutional flows and current prices require the application's usual local
configuration and refresh processes. No credentials or private account state
are supplied. A historical snapshot must never be labelled as current/live.

Full training checkpoint archives, candidate models, training datasets, and
roughly 15 GB of historical MLflow model copies remain local. The included model
artifacts are sufficient for loading the current saved inference models with
their matching Python dependencies; the selected records do not reproduce
every original training environment or experiment.
