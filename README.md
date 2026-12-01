# Tradox

Indian equity research and manual paper-trading platform with market charts,
multi-horizon forecasts, news sentiment, forecast audits, backtesting, and an AI
copilot for chat and voice interaction.

## Repository contents

- `backend/`: FastAPI services, REST/WebSocket APIs, model training and inference
  code, data-refresh scripts, and tests.
- `frontend/`: Next.js/React terminal, charts, research panels and copilot UI.
- `configs/`: application, universe and model configuration.
- `COPILOT_SETUP.md`: copilot configuration and paper-order confirmation behavior.
- `PREDICTION_READINESS.md`: prediction validation notes and limitations.

The forecasting pipeline combines LightGBM, BiGRU, a guarded BiLSTM contribution,
FinBERT sentiment, and institutional-flow context. Availability varies with local
models and data. Forecasts support research; paper trades simulate execution and
do not establish real-money trading performance.

## Local development (Windows / Python 3.11)

The existing configuration contains absolute `D:/tradox` paths, including the
backend environment-file path. For the current setup, clone to `D:\tradox`.
Other locations require reviewing path settings before running. Current local
model weights and historical feature data are included, together with market
and forecast-audit CSV snapshots. Credentials and raw account databases remain
excluded. See [shared artifacts](docs/ARTIFACTS.md) for provenance and limitations.

```powershell
cd D:\tradox
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item .env.example .env
```

Fill in your own credentials locally. Keep the existing dependency constraints,
especially `numpy<2`; do not upgrade packages just to run this snapshot.

Before starting the backend, optionally restore the shared historical candles
and forecast audits into fresh local databases:

```powershell
.\.venv\Scripts\python.exe backend\scripts\restore_shared_snapshot.py
```

The restore verifies artifact checksums and leaves existing nonempty tables
untouched. This loads historical records, not current market data. Broker
authentication and a fresh data refresh are still needed for current sessions.

Backend terminal:

```powershell
cd D:\tradox
.\.venv\Scripts\python.exe backend\run.py
```

Frontend terminal:

```powershell
cd D:\tradox\frontend
npm ci
npm run dev
```

Frontend: `http://localhost:3000`. API documentation:
`http://127.0.0.1:8000/docs`. Authenticate Upstox through
`http://127.0.0.1:8000/auth/upstox/login` when broker access is needed.
Use the refresh scripts in `backend/scripts/` for locally configured market data;
review their prerequisites before running a full-universe refresh.

## Private and generated artifacts

Do not commit populated environment files, provider/broker tokens, Telegram
sessions, raw SQLite databases, private portfolio/chat data, model archives,
full experiment runs, logs, recordings, or dependency/build folders. `.gitignore`
allows only the reviewed models, feature files, CSV snapshots and backtest JSONs.
The launch intro video is also excluded; restore
`frontend/public/intro/tradox-intro.mp4` locally if that optional asset is needed.
The frontend audio-worklet JavaScript is source code and is included.

See `COPILOT_SETUP.md` for provider configuration, data-sharing choices and
explicit confirmation of manual paper orders.
