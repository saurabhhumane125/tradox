# Tradox terminal refactor plan

## Follow-up: chart still appearing to end on 9 October

- Found explicit Next.js development-server errors blocking JavaScript chart chunks from `127.0.0.1`. Added the two local hosts to `allowedDevOrigins`; restarted the frontend and verified that direct browser initialization on port 3000 now completes. No wildcard development origins were added.
- The shared chart previously fitted its range once, before a delayed session response could arrive. It now opens on the latest 100 candles with right margin, follows appended bars when already at the latest position, and preserves deliberate panning. Added **Latest** and an explicit **Latest candle** timestamp.
- Direct headless Chrome verification against the running development frontend confirmed RELIANCE's last candlestick and visible range both end on **2026-10-12**. The production build was also checked in an isolated browser setup. The test browser used its own profile; its local-network permissions do not change the user's browser settings.
- Additional direct browser checks confirmed **12 October** daily candles for TCS and legacy TATAMOTORS (broker TMPV); switching TMPV to five-minute mode displayed today's intraday bars with IST timestamps. The isolated QA browser and temporary port-3001 server were closed after verification; the active frontend remains on port 3000.
- Production build, TypeScript, and `node scripts/verify-chart-lifecycle.cjs` pass. The new regression exercises historical data arriving before today's session, the latest-date label, and manual pan preservation. This verifies the stock chart path; broader UI flows still need browser QA.

## Daily data and current-session chart update — 12 October 2026

- Ran the ordered daily refresh and audit script, then a two-symbol supplement after repairing broker mappings. Combined results: **100 daily feature sets rebuilt, 100 symbols with five-horizon forecasts, 438 matured audit rows resolved, 12 stale rows closed**, and CSV regenerated at `D:/tradox/data/exports/multi_horizon_audit_pivoted.csv`. Refresh row counts are upserts, not counts of newly added sessions. Reports are in `logs/daily-refresh-result.json` and `logs/daily-refresh-supplement.json`.
- Completed historical daily data remains dated **9 October**. A separate read-only `/market/session/{symbol}` endpoint uses broker current-session candles and REST quotes; these forming bars are not persisted into daily model inputs or audit outcomes. Verified RELIANCE daily session data dated **12 October**, plus 53 five-minute candles through 13:35 IST at the sampled request.
- Stock history now refreshes every 30 seconds; current-session candles and header REST quotes refresh every 15 seconds with server-side caching, request coalescing, bounded concurrency, explicit errors and receipt timestamps. Charts merge session candles with stored history and format intraday axes in IST. This is REST polling, not a verified sub-second broker WebSocket feed.
- Preserved logical `TATAMOTORS` and `ZOMATO` symbols, database keys and URLs while mapping the broker requests to `TMPV` and `ETERNAL`, only when the broker master confirms the expected ISIN. TMPV is the continuing legacy security; the separately listed TMCV is not substituted. Sources: [NSE name/symbol circular](https://nsearchives.nseindia.com/content/circulars/CML70875.pdf), [Eternal corporate filing](https://nsearchives.nseindia.com/corporate/ZOMATO_01052025153827_EternalShareholderslettersigned.pdf), and the downloaded broker instrument master.
- Audit maturity now excludes targets due today before 16:00 IST. A scoped check of this refresh found **zero** prematurely resolved today-target rows; no resolved rows needed reopening. Existing weekend/session fallback policy remains unchanged. The legacy 15:45 EOD run therefore leaves today's targets pending until a later resolver run; the manual workflow after 16:00 handles that run.
- Added `backend/scripts/refresh_daily_audit.py` for repeatable download → features → forecasts → matured audits → CSV. It does not explicitly train models or place orders. Existing startup retraining remains independently scheduled.
- **11 backend tests pass**, including session caching/failures, verified symbol mapping, and IST audit cutoff. Current-session API follows the [Upstox V3 intraday candle documentation](https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/). Browser visual/interaction QA remains unverified.
- Final production build and frontend regressions pass. Restarted API returned HTTP 200 for current-session RELIANCE daily/five-minute candles and both renamed symbols, with nonempty 12 October candles and REST quotes. Universe reports 100 symbols; audit pivot returns 100 latest rows dated 12 October. Stock and audit frontend pages return HTTP 200. Combined refresh totals are also recorded in `logs/daily-refresh-summary.json`.

Run the daily workflow after 16:00 IST (authenticate first when needed):

```powershell
cd "D:\tradox - Copy"
.\.venv\Scripts\python.exe backend/scripts/refresh_daily_audit.py
```

Optional subset: append `--symbols RELIANCE TATAMOTORS ZOMATO`. Active services still use configured data/model paths under `D:/tradox`; this checkout's source changes do not relocate those assets.

## Implementation progress — first overhaul pass

Implemented in the active `D:\tradox - Copy` checkout:

- Shared terminal palette, square panels, dense tables, tabular numbers, keyboard focus styles, and reduced-motion handling. Removed decorative motion components and their existing typing failures without package changes.
- Compact responsive navigation and top bar; native modal symbol search with Ctrl/Cmd+K, arrow navigation, Enter, Escape, and the real universe endpoint. Broker authentication, stream transport, and populated ticks have separate labels.
- One application-level price subscription, cancellable reconnects, current callback refs, batched validated store updates, and source/receipt metadata. Price cells show source or stale state and a 220ms change highlight.
- Dense overview, sortable/filterable screener, news wire, forecast comparison table, forecast audit, backtest execution audit, and manual paper desk. Audit distinguishes pending/stale/resolved observations and shows no-sample states instead of fabricated accuracy.
- Client-only chart loading, common candle/volume normalization, duplicate rejection, stable chart lifecycle, and native price overlays. A selectable **3×/6×ATR reference** uses the existing indicators endpoint; engine levels remain separately selectable. Missing ATR hides reference levels instead of inventing values. The checked-in engine config is 1.5×ATR stop and 2×/3×ATR targets and remains unchanged.
- Explicit manual market/limit ticket, strict positive whole-share validation, symbol validation, long-position bracket validation, holding-limited sells, submission guards, order statuses, execution fees, and scoped query invalidation. The existing simulator fills limit orders at their requested price and sells existing holdings; the interface describes these constraints.
- Autonomous controls removed from navigation and paper entry. The legacy `/agent` UI redirects to manual paper trading; backend routes are preserved. The floating assistant is no longer mounted over trading panels.
- Bounded serial worker lanes for model work, sentiment work, indexing, and maintenance. Prediction aggregation and forecast fusion now include synchronous feature/store work within their worker boundaries, using existing singleton services and their existing per-call connections. News inference/persistence, sentiment feature injection, background indexing, and model monitoring also yield the API event loop. Indexing has a cooperative stop flag between documents.

Validation completed:

- `node scripts/verify-terminal.cjs`: passes order-input, candle/timezone/deduplication, missing-value, socket lifecycle, and tick-store regression checks without broker mutations.
- `python -m unittest app.test.test_inference_executor app.test.test_forecast_offloading -v`: **6 tests pass**, covering responsiveness, cancellation/backpressure, failures, original fusion weights/horizons, audit opt-out, background-indexing cancellation, and scheduled training with promotion serialized on the prediction lane. Stores/models are substituted; tests do not write portfolio databases.
- Production build: **passes**, including TypeScript and generation of all application pages. Verification uses `TRADOX_BUILD_DIR=verify` and `.next-verify`, separate from active `.next`; Next.js added the corresponding generated-type includes to `tsconfig.json`. The verification directory is ignored.
- Updated frontend `/`, stock detail, screener, news, manual paper, backtest, and audit return HTTP 200; `/agent` returns HTTP 307. These are HTTP checks, not browser interaction tests.

Runtime verification remains separate from source validation. Interim warm forecast samples succeeded, but concurrent health probes also showed a multi-second outlier, followed by repeated health timeouts around source reloads. Inspection found synchronous indexing, sentiment/monitoring batches, scheduled LightGBM retraining, and NSE scheduler requests on the API event loop. These now use bounded worker lanes. Scheduled training runs separately; model promotion uses the prediction lane because it clears/reloads shared model caches. FII/DII, options, events, and sector fetches share a serial market-data lane. System-health sampling also runs outside the event loop.

After a controlled restart, health, universe, daily prediction, and five-horizon forecast returned HTTP 200. Three health requests overlapping outstanding forecasts took **5.1ms, 3.9ms, and 4.7ms**; combined forecast/probe times were **268.1ms, 497.2ms, and 171.6ms**. Separate startup health samples ranged **18.6–206.9ms**. These small diagnostic samples establish responsiveness during sampled inference, not universal sub-100ms performance. Two price WebSocket frames arrived successfully with empty data, consistent with the existing development-mode upstream restriction; populated ticks remain unverified.

The original unresponsive reload process was stopped. One verification backend is running from this checkout on port 8000 using Uvicorn without auto-reload. Existing startup settings automatically triggered data refresh and retraining; those settings and promotion thresholds were preserved. Browser rendering, hydration, accessibility behavior, and real populated market ticks remain unverified.

No orders or position closes were submitted, no autonomous/live workflows were activated, and no dependency pins, model formulas, auth layers, database schemas, WAL settings, or backend route files were changed. Original inspection findings below are retained as the baseline; the implemented status above supersedes their proposed-work status.

## Inspected baseline

Work in `D:\tradox - Copy`, the active authorized workspace. Runtime code contains some absolute `D:/tradox` asset paths; inventory these before running model-dependent checks. This checkout has no Git repository metadata at its root.

- Frontend declares Next.js 16.3.0, React 19.2.8, Tailwind 4, Zustand 4, React Query 5, and Lightweight Charts 4.2. Preserve dependency files. Read the installed Next.js documentation as required by `frontend/AGENTS.md`.
- `globals.css` contains font imports and basic colors, but no definitions for the shared `card`, `tag`, button, price, and signal classes used by pages. Most presentation is repeated inline.
- `layout.tsx` uses a 220px fixed sidebar, large content gutters, and a 1600px content cap. Sidebar exposes autonomous Agent navigation; paper trading also exposes an agent portfolio selector.
- `TopBar.tsx` already queries `/stocks/universe` for text search. Extend this source rather than introducing a hardcoded stock list. Its market-open indicator uses weekday/time only, so it cannot establish holiday-aware exchange status.
- Stock detail statically imports `CandleChart`. Chart recreation depends on candles, predictions, and timeframe; volume and OHLC use inconsistent timestamp normalization. Risk lines use separate short line series, with no entry line.
- `createWS` reconnects on every close, including intentional cleanup. The hook retains its original callback, and the store discards tick timestamps. The dashboard subscribes to prices but its signal rows display stored prediction prices.
- Paper entry uses `parseInt(qty) || 1`, automatically selects limit orders based on a nonempty price, and invalidates all query caches after success. Preserve the existing request contract while fixing validation and invalidation scope.
- Async prediction aggregation calls `predictor.predict` synchronously. Multi-horizon generation calls GRU/LSTM helpers synchronously. Async news processing directly calls FinBERT analysis. These paths need bounded thread-pool offloading.
- The multi-horizon implementation contains the required LSTM modifier of `0.008`; preserve it and the existing five-brain fusion mathematics.
- `backend/requirements.txt` currently contains base API/data dependencies, without NumPy or Torch entries. Do not alter it. Verify installed NumPy compatibility separately; the requested `numpy<2` pin is not represented in this file.
- The backend was unavailable during initial inspection. The subsequent running-service checks below supersede that availability finding.

## Running-service verification — 12 October 2026

The frontend responds on `http://127.0.0.1:3000`; the backend responds on `http://127.0.0.1:8000`. Backend health reports `development`, authenticated, and a 100-stock universe. The workspace Python environment has NumPy **1.26.4**, satisfying the runtime `numpy<2` constraint; dependency files were not modified. This version check does not establish the versions in a separately launched interpreter.

### Verified HTTP behavior

All sampled backend requests returned HTTP 200: health, universe, RELIANCE daily history (30 candles), BUY screener (42 rows at sampling), recent news, audit summary and pivoted audit, manual portfolio and orders, RELIANCE prediction, and multi-horizon forecast. News reports a total count independently from its capped returned list; present those as separate quantities.

The frontend home page and `/stock/RELIANCE`, `/screener`, `/news`, `/paper-trading`, `/backtest`, and `/audit` returned HTTP 200 and HTML. These checks establish route responses only; browser rendering, client requests, hydration, and interactions remain unverified.

The forecast returned T+1, T+3, T+7, T+14, and T+30. Its reported model contributors were LightGBM, GRU ONNX, LSTM PyTorch, and institutional flow. FinBERT was not listed in this sampled response; that alone does not establish a model failure, since contributor inclusion depends on nonzero sentiment. Inspect freshness and availability separately from model contribution.

### Latency baseline

Local Python HTTP client, persistent connection, 12 sequential requests per lightweight endpoint. Nearest-rank p95 equals the maximum at this small sample size; this is a diagnostic baseline, not a statistically robust load test.

| Request | Samples | Median | p95 / maximum |
| --- | --- | --- | --- |
| `/health` | 12 | 6.9ms | 49.2ms |
| `/stocks/universe` | 12 | 8.3ms | 761.8ms |
| RELIANCE daily prediction | 1 | 732.3ms | Not estimated |
| RELIANCE multi-horizon forecast | 1 | 1941.4ms | Not estimated |

In a separate concurrency probe, a health request issued 100ms after starting a forecast took **1770.8ms**; the combined probe completed in **1874.1ms**. Together with synchronous inference in async service paths, this supports prioritizing event-loop responsiveness. A single probe does not attribute every latency outlier to inference, nor establish cold versus warm model latency.

### Streaming behavior and source semantics

Five `/ws/prices` frames arrived with `type: price_update`, each containing an empty `data` object, at approximately 996–1014ms intervals. Health also returned empty buffer statistics. Transport connectivity is working; populated tick delivery is not established.

Startup code in `backend/app/main.py` starts the upstream Upstox stream only in production mode and during its market-hours check. The current development mode skips it. Do not switch runtime mode merely to populate the UI. Diagnose and expose this state as `stream connected / no ticks` or equivalent, separately from authenticated REST quotes.

The RELIANCE prediction reports `price_source: LTP`, obtained through the existing REST quote service. `stocks.py` can replace response `current_price` with LTP while retaining `model_price` for model economics. Chart risk overlays and expected-return calculations must therefore use the appropriate model/entry basis; the live header uses `display_price`. The service's LTP as-of field is a date, not a true tick timestamp: do not present it as proof of sub-second freshness.

### Existing TypeScript failures

`node node_modules/typescript/bin/tsc --noEmit --incremental false` failed with **15 diagnostics**:

- Six motion-component prop errors across dashboard, news, backtest, paper trading, agent page, and AssistantWidget.
- Nine optional-number argument errors in `PredictionPanel.tsx`.

Resolve these using typed missing-data handling and ordinary semantic elements where decorative motion is removed. Preserve package versions; do not suppress diagnostics with broad casts or disable checking. Legacy agent code still participates in compilation even after its navigation is removed.

### Revised implementation order

1. Fix bounded inference offloading and baseline type errors before relying on responsiveness or build claims.
2. Implement shared design tokens, shell, and command search.
3. Repair socket lifecycle and introduce explicit source, freshness, and empty-stream states.
4. Refactor stock detail/chart and decision-support tables.
5. Harden manual paper entry and expose pending orders using the verified existing order fields.
6. Repeat concurrency, contract, TypeScript, production-build, and browser checks after implementation.

No trades, position closes, agent activation, runtime-mode changes, or backtest runs were performed. Forecast probes used `log_audit=false`; prediction GETs may persist normal prediction records through the existing service. No production build was run against the active development output directory. Application code remains unchanged.

## 1. Shared terminal design system

Edit `frontend/src/app/globals.css` and migrate inline presentation in the touched components to reusable classes.

| Token | Value / behavior |
| --- | --- |
| Canvas | `#080B0F` |
| Panel | `#0E131A` |
| Border | `#161C24`, 1px |
| Primary text | `#E0E6ED` |
| Secondary text | `#8A99A8` |
| Bullish / bearish / neutral | `#00E676` / `#FF1744` / `#FFC107` |
| Navigation / focus | Primary text and amber; reserve green/red for financial meaning |
| Typography | Inter; JetBrains Mono with tabular numerals for values |
| Scale | 11–12px dense data, 12–13px controls, 16px page titles |
| Spacing | 4px base unit; 8–12px panel padding |
| Geometry | Square panels and controls; no gradients or glow |
| Motion | 180–250ms price-change highlight; respect reduced motion |

Create shared panel header, signal badge, data table, empty/error/loading state, and price tick components. Define visible keyboard focus styles, semantic form labels, table headers, and text indicators alongside color. Retain readable contrast instead of the existing extremely dim labels.

## 2. Application shell and symbol command search

Update `layout.tsx`, `Sidebar.tsx`, `TopBar.tsx`, and `PageHeader.tsx`.

- Compact approximately 156px navigation and 40px top bar; 12px workspace gutters; allow wide monitors to use their available width.
- Responsive navigation and page grids; prevent fixed chart/order columns from pushing content off narrow screens. Horizontally scroll dense tables within their own containers.
- Navigation focuses on Overview, Stocks, Screener, Manual Paper, News, Backtest, Audit, Monitoring, and Settings. Remove autonomous Agent controls from the terminal experience while preserving legacy backend contracts.
- Add a command dialog using the existing universe query: Ctrl/Cmd+K, filtering by symbol/name, arrow navigation, Enter selection, Escape dismissal, focus containment and restoration. Support loading, no results, and failed query states.
- Display actual API and price-stream state separately. Label clock-based market hours as a schedule estimate until authoritative exchange status is available.

## 3. Price transport and overview

Update `lib/websocket.ts`, `hooks/useWebSocket.ts`, and `store/tradingStore.ts` without changing the server message shape.

- Use an explicit subscription disposer, cancellable reconnect timer, bounded retry backoff, and a current callback ref. Intentional unmount must not reconnect.
- Mount a shared price subscription in the client shell so stock detail and paper entry receive ticks on direct navigation. Batch each received symbol map into one store update; avoid one store notification per stock.
- Preserve latest price, source timestamp, receive time, previous price, and connection state. Derive quote age; reject malformed numeric ticks.
- Show compact overview statistics, institutional-flow strip, sector table, signal blotter, and news queue. Use live prices when available and visibly distinguish EOD/prediction prices and stale ticks.
- A sub-second tick highlight describes frontend animation, not feed speed. The existing backend stream has a one-second send cadence and remains unchanged.

## 4. Stock detail and chart

Update `app/stock/[symbol]/page.tsx`, `CandleChart.tsx`, and prediction components.

- Load chart with `next/dynamic` and `{ ssr: false }` from a Client Component, with a stable-height loading state.
- Keep chart/series creation separate from data and overlay updates. Clean up observers and series on unmount; retain the viewport across quote/prediction updates.
- Normalize, validate, sort, and deduplicate timestamps once for both candles and volume. Validate OHLC and finite values.
- Use native horizontal price lines for entry, stop, and target, with readable axis labels. Preserve server-provided execution levels. If ATR-derived preview levels are shown, label them explicitly: long stop = entry − 3×ATR, target = entry + 6×ATR; reverse signs for short. Do not fabricate ATR when unavailable or replace the engine's risk calculations silently.
- Show price/source/age, timeframe controls, chart, prediction rationale, and multi-horizon forecasts in a dense responsive workspace.
- Preserve all existing prediction/history/news endpoint paths and timeframes.

## 5. Decision-support panels

- `MultiHorizonCard.tsx`: replace isolated horizon cards with a comparison table for T+1, T+3, T+7, T+14, T+30, direction, target, expected return, and confidence; show fused model provenance. Keep model output unchanged.
- `screener/page.tsx`: sticky table headers, numeric alignment, client sorting/filtering, symbol navigation, explicit refresh/as-of state, and separate failure/empty states. Preserve daily versus intraday behavior.
- `news/page.tsx` and stock news: dense rows with publication age, source, verification status, linked symbols, sentiment label and signed score. Distinguish absent sentiment from measured neutrality. Display decay metadata only when actually provided.
- `backtest/page.tsx` and `audit/page.tsx`: compact metrics and trade tables; distinguish realized audit observations from pending horizons. Show sample counts, error metrics, and costs available in the response. Use configured API origins for CSV exports. Do not invent confidence calibration, fees, or statistical significance.

## 6. Manual paper execution

Update `app/paper-trading/page.tsx` while retaining `/paper/*` contracts and existing engine singletons.

- Restrict the terminal ticket to the manual portfolio; remove the agent portfolio selector.
- Explicit market/limit selection, universe-backed symbol entry, positive integral quantity, finite positive price validation, and side-aware stop/target validation.
- Never coerce invalid quantities into one share. Block duplicate submissions while a request is pending.
- Preview notional and stop-based risk using a clearly labeled price source. Show unavailable values rather than guessed market prices or fees.
- Display server execution status, executed quantity/price, pending orders, rejection reasons, positions, and history distinctly. Do not label accepted limit orders as filled unless the server reports a fill.
- Scope cache invalidations to manual portfolio, orders, performance, and history. Preserve existing simulated fills/cost calculations and the established market-hours policy.

## 7. Inference responsiveness without route changes

Make narrowly scoped changes in prediction/news service implementations, leaving `backend/app/api/routes/` untouched.

- Introduce or reuse a bounded application-lifetime `ThreadPoolExecutor`; inspect runner/model initialization and thread safety before concurrent use. Serialize model access where necessary to avoid duplicate loading and GPU/RAM pressure.
- Offload synchronous model/sequence preparation and FinBERT loading/inference from async call paths. Preserve outputs, 60-bar lookback, LSTM weight guard, sentiment decay, and failure fallbacks.
- Reuse `news_db`, existing paper managers, and `MarketPriceService` instances. Inspect singleton initialization before moving work across threads; do not share thread-affine SQLite connections unsafely.
- Preserve schemas, auth layers, SQLite pragmas, all dependency manifests/locks, and model assets. Do not activate autonomous or RL workflows.

## Validation and completion criteria

1. Record baseline TypeScript/build results before implementation and compare after the refactor. Use the installed toolchain; no dependency upgrades.
2. Verify keyboard search, focus behavior, narrow/wide layouts, chart direct navigation, and stale/loading/error states in the available local preview workflow.
3. Exercise socket cleanup/reconnect and duplicate/out-of-order candle handling with meaningful regression checks.
4. Verify invalid paper inputs never submit; valid tickets retain the API payload contract. Use isolated temporary storage for execution tests, never the user's portfolio databases.
5. Test async inference with substituted slow model calls to verify an independent coroutine keeps progressing. Verify fusion results and guards remain stable.
6. When the backend is available, check health, universe, history, prediction, forecast with `log_audit=false`, screener, news, audit, manual portfolio/orders, and price WebSocket message contracts without placing orders or enabling agent workflows. Avoid repeated expensive all-stock inference during latency checks.
7. Report p50/p95/p99 separately for cached reads, cold/warm inference, and concurrent inference plus lightweight reads. Target sub-100ms for lightweight warm reads; do not claim every model request achieves it without measurement. Measure socket delivery cadence and UI rendering separately.
8. Report runtime or visual checks that could not be performed. Inspection alone establishes neither production readiness nor improved forecast accuracy.

This document records the baseline, implementation sequence, first-pass changes, and verification limits. See the implementation progress section for current status.

## Prediction integrity follow-up — 12 October 2026

Implemented immutable audits, read-only forecast viewing, model/feature provenance, label-maturity metadata, purged timestamp-grouped LightGBM/GRU validation, baseline-gated candidate promotion and same-holdout incumbent comparisons. Corrected GRU training window/label alignment. Existing deployed models and swing fusion weights are preserved. See [PREDICTION_READINESS.md](PREDICTION_READINESS.md) for evidence, limitations and the remaining point-in-time backtest, calibration, horizon-model and forward-paper work. Software verification does not establish real-trading profitability.

## Daily refresh — 13 October 2026

Authenticated and refreshed all 100 symbols: 100 daily and 400 intraday feature sets rebuilt, 400 intraday predictions, and five-horizon forecasts for 100 symbols. All four intraday timeframes reach 13 October; broker historical daily candles currently reach 12 October. The post-close workflow imports actual session candles for native intraday intervals and derives 5m/15m, while daily audit outcomes continue to use published historical closes. Run `backend/scripts/refresh_daily_audit.py --all-timeframes` with the root virtual environment for this workflow.

Fixed the incremental downloader skipping yesterday's data and added daily-coverage checks to the audit resolver. Backed up and returned 102 premature outcomes from this refresh to pending without changing their original forecasts; regenerated the audit CSV. The initial smoke report's resolved count is superseded by that reconciliation. All 21 backend regression tests passed. One older TATAMOTORS backfill chunk was rejected by the broker; current-session coverage succeeded. See [the dated report](logs/daily-refresh-2026-10-13.json).

## Shared UI experience — 14 October 2026

Applied the launch ident's restrained brand language across the terminal: green X branding, consistent sidebar and active navigation, workspace location, keyboard search, IST clock and distinct broker/feed states. Refined shared headers, typography, panel spacing, tables, form controls and focus states. Added a 240 ms route entrance without replaying the launch intro or animating polling updates; reduced-motion preferences are respected.

Overview now includes a three-step research rail, structured institutional cash-flow context, eight preview signals linking to the complete screener, and a compact news wire. Stock controls and loading states use the shared components; missing news sentiment is explicit. Model-score labels avoid implying calibrated win probabilities. Manual buy/sell controls retain green/red signaling and ticket validation. Monitoring presents health, quality, model and alert tables instead of raw JSON, reads existing background results, and retains explicit retraining actions. Settings uses the same panels and controls with refresh/error states.

Verification: TypeScript and the 13-route production build passed, as did terminal and chart regression scripts. A real isolated browser reviewed eight secondary screens and Overview, four layouts at 390 px, workflow navigation, symbol selection by keyboard, sell-side color, paper-ticket persistence during polling and absence of runtime exceptions. No orders or retraining actions were submitted. Screenshots and review results are under [logs/premium-ui](logs/premium-ui/review.json). Some screenshots show genuine loading states; this review does not certify every data state or backend latency. Backend routes, model inference and dependency pins were not changed by this UI pass.

## Overview composition — 15 October 2026

Replaced the equally weighted status panels and onboarding rail with a branded opening that continues the launch ident: “Clarity before every trade,” a two-number research snapshot, quieter operational status and compact dated institutional flow. The main workspace now prioritizes Signal watch with live Buy/Sell/Hold filters, instrument/company identity, quotes, target, heuristic score and risk/reward. Stop columns appear only when values exist. Supporting news has a lead headline and source/sentiment metadata; sector changes use data-backed diverging bars, followed by the existing event calendar. Missing values and empty directions remain explicit.

TypeScript, production build, terminal and chart checks passed. Browser verification covered live filter changes (including genuine empty Sell/Hold results), 390 px and 320 px layouts without document overflow, navigation and the button-free intro-to-Overview handoff. Screenshots and the focused review are in [logs/premium-ui](logs/premium-ui/overview-review.json). No broker, execution, data refresh or prediction formulas were changed.
