# Tradox Copilot: Gemini chat, male voice and paper orders

## Live conversation

Click **Live voice** for continuous two-way conversation. Start speaking and
pause naturally: Gemini Live detects your turn and streams a male Charon reply.
Speak again to interrupt; local playback stops as soon as speech is detected,
and Gemini cancels its response. Live mode needs no Record/Send/transcribe step.
Live transcripts appear alongside checked research sources in the conversation.
The existing Record button still provides an editable transcript when preferred.

Only an explicitly started call opens the microphone. **End call**, closing the
panel, disconnects and errors release all microphone tracks, audio nodes and the
WebSocket. No automatic reconnection reopens your microphone. Headphones help
avoid speaker echo; browser echo cancellation is requested. Each call lasts up
to ten minutes. Model access/quota failures are displayed without provider keys.

Optional: `COPILOT_GEMINI_LIVE_MODEL=gemini-3.8-live`. The existing dedicated
Gemini key is reused server-side. No key or provider URL reaches the browser.
The local `/assistant/copilot/voice/live` WebSocket relays 16kHz PCM microphone
frames to Gemini and returns 24kHz audio chunks without waiting for a WAV file.
Tools cover research, fixed project-page navigation, paper-order preparation and
cancelling unexecuted reviews. Live voice cannot confirm an order: use the pinned
Confirm BUY/SELL card inside Copilot. The call remains open and reads back the
actual execution result. Page/chart context can change during a call; permission
changes require starting a new call.

Paper commands are enabled by default following the user's authorization; the
checkbox can disable them. Say 'buy this stock', answer 'ten shares', and confirm
the resulting card without opening the paper-trading drawer. Company names and
spoken quantities are resolved from the actual user utterance. Missing details
are remembered for five minutes within the same chat session. 'Sell all of this
stock' uses the actual manual holding; 'cancel the review' cancels only unexecuted
Copilot reviews. No order is inferred from an assistant answer or headline.

Verification: run `node scripts/verify-live-voice.cjs` from frontend and include
`app.test.test_copilot_live` in the backend unittest command below.

Open **Ask Tradox** in the terminal. Chat follows the selected stock/timeframe.
Voice input becomes an editable draft; review it before Send. Recording starts
only on Record and stops after 30 seconds or when the panel closes.

## Configuration

Add `COPILOT_GEMINI_API_KEY=your_key` to the workspace root `.env`.
Keep the existing `GOOGLE_AI_API_KEY`, `GROQ_API_KEYS` and broker settings: other
features may use them. The dedicated key selects Gemini automatically unless
`COPILOT_PROVIDER` explicitly selects another provider. Never use NEXT_PUBLIC
variables for private keys. Never commit the populated .env.

Optional settings:

```dotenv
COPILOT_PROVIDER=gemini
COPILOT_GEMINI_MODEL=gemini-3-flash-preview
COPILOT_GEMINI_TTS_MODEL=gemini-3.8-flash-lite-tts
```

Male voice is Charon. Chat, transcription and speech require the model access,
quota and billing available to this key's Google project. Configuration status
only confirms a key is present; provider failures appear in the panel. There is
no silent provider or browser-voice fallback. Existing Groq support is retained
with `COPILOT_PROVIDER=groq`, `GROQ_API_KEY` and optional `GROQ_CHAT_MODEL`.

Restart the backend to load source changes. Key settings are reread per request.
No new packages or changes to pinned requirements are required.

## Paper buy/sell

Enable **Allow paper orders**, then ask `BUY 10 TCS` or `SELL 5 RELIANCE`.
This also permits sharing manual paper portfolio context with the configured AI
provider. Specify a numeric quantity and supported ticker; the selected stock
can supply the ticker when none is named. Only one market-order review is
prepared per message. Limit orders remain available on the manual Paper desk.

A review shows symbol, side, quantity, estimated fill/notional/fees, the paper
engine's actual price source and as-of date. Stored daily prices are labelled
as stored, never live. Click **Confirm paper BUY/SELL** to execute through the
existing manual paper engine. Voice or chat confirmation alone cannot execute.
Reviews expire after 120 seconds; a price move above 1% requires a new review.

Each immutable, session-bound review can execute at most once. Duplicate clicks
and retries return the same result. A backend restart invalidates reviews.
Uncertain execution errors cannot be retried: inspect the Paper desk first.
Manual paper orders have no position-count, allocation-percentage, daily-loss
or simulated-volume caps. Full requested quantities fill when cash/holdings
permit; fees and slippage remain. Paper simulation supports the manual desk's out-of-hours behavior.
There is no live broker trading, short selling or autonomous/agent access.

## Context and privacy

Messages, requested evidence and recordings go to the configured provider.
Personal paper context requires Include paper data or Allow paper orders.
Research tools read existing endpoints/singletons, stored predictions and saved
backtests. Swing queries disable audit logging. The assistant cannot retrain,
refresh datasets, run backtests, resolve audits or change settings. Its policy
covers all five brains, date/source limitations and heuristic model scores.

History reuses existing assistant tables. No database schema, WAL settings,
working REST/WebSocket route, broker authentication or ML fusion is changed.
Provider calls are asynchronous; storage reads and paper execution are offloaded.
Provider errors omit raw upstream bodies and credentials.

Additive endpoints under `/assistant/copilot`:

- GET `/status`
- POST `/chat`
- POST `/voice/transcribe` (multipart audio)
- POST `/voice/speak` (JSON text)
- POST `/orders/{id}/confirm` (session_id, X-Tradox-Order-Review: confirm)
- POST `/orders/{id}/cancel` (session_id)

The local application is intended for loopback use. Review endpoints enforce
trusted frontend origins and immutable session-bound tickets, not multi-user
identity; a public deployment needs application authentication first.

## Verification

Run from backend:
`..\.venv\Scripts\python.exe -m unittest app.test.test_copilot app.test.test_copilot_orders_gemini -q`

Frontend: `npx.cmd tsc --noEmit`, then build using `TRADOX_BUILD_DIR=verify`.
Browser QA uses mocked API/audio/order data and never places real paper orders.

The voice display uses circular curves driven by real microphone/playback levels,
with listening, thinking and speaking states and reduced-motion support. A new
utterance starts a fresh review flow; completed/cancelled reviews cannot suppress
the next order or cause an automatic duplicate. Explicit preparation errors and
expired-review states are shown in Copilot. `get_project_guide` exposes a bounded
structured guide for all major project modules without reading private files.
