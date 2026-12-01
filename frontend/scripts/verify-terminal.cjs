// Focused regression checks using the installed TypeScript compiler; no broker calls.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ts = require("typescript");
function load(file, extra = {}) {
  const module = { exports: {} };
  const source = fs.readFileSync(path.join(__dirname, "..", "src", file), "utf8");
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
  vm.runInNewContext(compiled, { module, exports: module.exports, require, console, process: { env: {} }, ...extra }, { filename: file });
  return module.exports;
}

const { buildManualOrder } = load("lib/paperOrder.ts");
const ticket = { symbol: " reliance ", side: "BUY", quantity: "2", orderType: "market", price: "", stop: "90", target: "120" };
assert.equal(buildManualOrder(ticket, ["RELIANCE"], 100).quantity, 2);
assert.equal(buildManualOrder(ticket, ["RELIANCE"], 100).symbol, "RELIANCE");
assert.equal(buildManualOrder(ticket, ["RELIANCE"], 100).price, undefined);
for (const quantity of ["", "0", "-1", "1.5", "1abc", "Infinity", "9007199254740992"]) assert.throws(() => buildManualOrder({ ...ticket, quantity }, ["RELIANCE"], 100));
assert.throws(() => buildManualOrder(ticket, ["TCS"], 100));
assert.throws(() => buildManualOrder({ ...ticket, orderType: "limit", price: "0" }, ["RELIANCE"], 100));
assert.throws(() => buildManualOrder({ ...ticket, stop: "101" }, ["RELIANCE"], 100));
assert.throws(() => buildManualOrder({ ...ticket, target: "99" }, ["RELIANCE"], 100));
assert.throws(() => buildManualOrder({ ...ticket, side: "SELL" }, ["RELIANCE"], 100, 1));
assert.equal(buildManualOrder({ ...ticket, side: "SELL" }, ["RELIANCE"], 100, 2).stop_loss, undefined);
assert.equal(buildManualOrder({ ...ticket, orderType: "limit", price: "105" }, ["RELIANCE"], 100).price, 105);

const { normalizeCandles } = load("lib/chartData.ts");
const candle = { date: "2026-10-09", open: 100, high: 110, low: 90, close: 105, volume: 20 };
const normalized = normalizeCandles([candle, { ...candle, close: 106 }, { ...candle, date: "2026-10-08" }, { ...candle, date: "invalid" }, { ...candle, date: "2026-02-30" }, { ...candle, high: 99 }, { ...candle, close: NaN }], "day");
assert.equal(normalized.length, 2);
assert.equal(normalized[0].time, "2026-10-08");
assert.equal(normalized[1].close, 106);
const sessionChart = normalizeCandles([candle, { ...candle, date: "2026-10-12", close: 102 }, { ...candle, date: "2026-10-12", close: 107 }], "day");
assert.equal(sessionChart.length, 2);
assert.equal(sessionChart[1].time, "2026-10-12");
assert.equal(sessionChart[1].close, 107);
const intraday = normalizeCandles([{ ...candle, date: undefined, datetime: "2026-10-09 09:15:00" }, { ...candle, date: undefined, datetime: "2026-10-09T03:45:00Z", close: 107 }], "5minute");
assert.equal(intraday.length, 1);
assert.equal(intraday[0].time, Date.parse("2026-10-09T03:45:00Z") / 1000);
assert.equal(intraday[0].close, 107);

const { fmt } = load("lib/formatters.ts");
for (const value of [undefined, null, NaN, Infinity]) { assert.equal(fmt.price(value), "\u2014"); assert.equal(fmt.pct(value), "\u2014"); }
assert.equal(fmt.sentiment(undefined), "Unavailable");
assert.equal(fmt.sentiment(0), "Neutral");
assert.ok(fmt.inr(100).startsWith("\u20B9"));

const sockets = [];
const timers = new Map();
let timerId = 0;
class Socket {
  constructor(url) { this.url = url; sockets.push(this); }
  close() { this.closed = true; this.onclose?.(); }
}
const { createWS } = load("lib/websocket.ts", { WebSocket: Socket, setTimeout: fn => { timers.set(++timerId, fn); return timerId; }, clearTimeout: id => timers.delete(id) });
const messages = [];
const subscription = createWS("/ws/prices", msg => messages.push(msg));
sockets[0].onmessage({ data: "invalid JSON" });
sockets[0].onmessage({ data: '{"type":"price_update","data":{}}' });
assert.equal(messages.length, 1);
sockets[0].onclose();
assert.equal(timers.size, 1);
subscription.close();
assert.equal(timers.size, 0);
assert.equal(sockets[0].closed, true);
assert.equal(sockets.length, 1);
const second = createWS("/ws/prices", () => {});
sockets[1].onclose();
const retry = [...timers.values()][0]; timers.clear(); retry();
assert.equal(sockets.length, 3);
second.close();
assert.equal(sockets[2].closed, true);

const { useTradingStore } = load("store/tradingStore.ts");
useTradingStore.getState().applyTicks({ RELIANCE: { price: 100, ts: "2026-10-12T09:15:00+05:30" }, BAD: { price: NaN } });
assert.equal(useTradingStore.getState().frameSymbolCount, 1);
assert.equal(useTradingStore.getState().quotes.BAD, undefined);
useTradingStore.getState().applyTicks({ RELIANCE: { price: 105, ts: "2026-10-12T09:16:00+05:30" } });
assert.equal(useTradingStore.getState().quotes.RELIANCE.previous, 100);
useTradingStore.getState().applyTicks({ RELIANCE: { price: 90, ts: "2026-10-12T09:14:00+05:30" } });
assert.equal(useTradingStore.getState().quotes.RELIANCE.price, 105);
useTradingStore.getState().applyTicks({});
assert.equal(useTradingStore.getState().frameSymbolCount, 0);
assert.equal(useTradingStore.getState().quotes.RELIANCE.price, 105);
console.log("Terminal regression checks passed: ticket validation, candle normalization, missing values, socket cleanup/reconnect, batched ticks.");
