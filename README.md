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
Other locations require reviewing path settings before running. Private data,
trained weights and broker sessions are intentionally excluded from this repo.
Restoring or generating those local artifacts is required for full forecasts.

```powershell
cd D:\tradox
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item .env.example .env
```

Fill in your own credentials locally. Keep the existing dependency constraints,
especially `numpy<2`; do not upgrade packages just to run this snapshot.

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
sessions, SQLite databases, market datasets, model weights, experiment runs,
logs, recordings, or dependency/build folders. `.gitignore` excludes these.
The launch intro video is also excluded; restore
`frontend/public/intro/tradox-intro.mp4` locally if that optional asset is needed.
The frontend audio-worklet JavaScript is source code and is included.

See `COPILOT_SETUP.md` for provider configuration, data-sharing choices and
explicit confirmation of manual paper orders.
