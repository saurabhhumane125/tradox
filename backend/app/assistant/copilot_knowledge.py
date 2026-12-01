"""Curated project guide. Never reads arbitrary files, .env or credentials."""
GUIDE = {
    "overview": {"purpose": "Indian-equities decision support and user-confirmed manual paper trading.",
        "pages": {"/": "Universe, stored signals, news count, dated institutional flows.", "/stock/SYMBOL": "Quotes, candles, indicators, stored brain fusion and swing horizons.",
            "/screener": "Filter existing signals; no bulk inference from Copilot.", "/news": "Dated news with sentiment and verification metadata.",
            "/paper-trading": "Manual simulated holdings, cash, order blotter, fees and closed trades.",
            "/audit": "Logged targets vs realized results, pending vs resolved samples.", "/backtest": "Historical strategy simulation and saved reports.",
            "/monitoring": "Recorded broker/data/model/system health.", "/settings": "Integration status and configuration."}},
    "brains": {"contributors": ["LightGBM: multi-timeframe tabular", "BiGRU: primary daily, 60-bar lookback",
        "BiLSTM: long-memory, guarded fusion weight 0.008", "FinBERT: news sentiment with 48-hour decay", "FII/DII: institutional cash-flow regime"],
        "limits": "Fusion scores are heuristic, not calibrated win probabilities. Inspect metadata to see which contributors were actually present. No sixth prediction brain or autonomous/RL execution."},
    "charts": {"library": "TradingView Lightweight Charts, client-side.", "timeframes": ["1minute", "5minute", "15minute", "30minute", "day"],
        "prices": "Broker session/LTP, stored candle close, feature/model basis and execution price are different. Quote fetch time is not market data time.",
        "levels": "Reference overlays use 3x ATR stop and 6x ATR target. Engine levels are separate; never silently replace either."},
    "forecasts": {"horizons": ["T+1", "T+3", "T+7", "T+14", "T+30"], "meaning": "Read returned horizon/session metadata. Targets are research, not profit promises.",
        "tools": "get_stock_snapshot reads existing stored predictions; get_swing_forecasts disables audit logging. Ask for explicit symbol/timeframe."},
    "paper": {"orders": "BUY/purchase, SELL/exit, spoken quantities, company names, selected-stock references and missing-detail follow-ups.",
        "confirmation": "Every order creates a new server-held review INSIDE Copilot. Only its Confirm BUY/SELL button executes. Verbal confirmations never execute.",
        "manual_limits": "No position-count, position-percentage, daily-loss or simulated-volume caps. Available cash including fees and actual SELL ownership still apply.",
        "execution": "Market simulation applies fees and slippage. Review prices may be stored daily features; show their source and date. Reviews expire after 120 seconds and >1% price movement requires a fresh review.",
        "repeat_orders": "Each spoken request is independent. A completed or cancelled review must not suppress the next review. Missing details persist for five minutes.",
        "cancel": "Cancel unexecuted reviews in this chat only. Sell all of this stock uses the manual holding. No live broker trades or short selling."},
    "news": {"source": "Existing NewsDB singleton and app news endpoints.", "sentiment": "FinBERT sentiment uses 48-hour exponential time decay; this is not a refresh interval.",
        "reading": "Check publication time, source, symbol relevance and verification. Empty results mean no matching items, not zero market risk."},
    "audit": {"meaning": "Compare logged forecasts with realized outcomes only after maturity. Pending rows are not failures or successes.",
        "reading": "Sample size, direction, horizon, coverage and as-of dates matter. Backtest returns are different from forecast-audit accuracy.",
        "copilot": "Reads existing audit rows and metrics; cannot resolve, fabricate or export audits on its own."},
    "backtest": {"meaning": "Historical simulation includes configured execution costs. Results do not establish future/live edge.",
        "copilot": "Can navigate to the lab and read existing saved reports for symbol/timeframe; does not launch a simulation or invent a missing report."},
    "operations": {"backend": "FastAPI with asyncio and heavy inference offloaded; pinned Python packages must remain unchanged, including numpy<2.",
        "frontend": "Next.js App Router, TypeScript, Zustand, Tailwind and Lightweight Charts.",
        "storage": "Existing SQLite WAL owners and parquet features. Do not create new service/database owners, alter schemas or pragmas.",
        "broker": "Upstox supplies authenticated REST and price streams. Broker status and candle freshness must be checked through existing endpoints.",
        "refresh": "Startup/EOD refresh depends on valid authentication and data availability. Refreshing candles/features is different from training models. Copilot does not refresh or retrain."},
    "voice": {"mode": "Gemini Live, continuous microphone PCM, native male Charon audio, automatic turn detection and barge-in.",
        "controls": "Explicit Live voice starts listening. End call/close/disconnect releases the microphone. No automatic microphone reconnection.",
        "privacy": "Requested context/audio goes to the configured provider. API keys stay on the backend. Page context can update during a call; permissions require a new call."},
}


def project_guide(topic):
    if topic == "all":
        return GUIDE
    return GUIDE[topic]
