// Exercise chart effects when historical data arrives before today's session.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const hooks = [];
let cursor = 0, pending = [], scrolls = 0, bars = [], visible = null;
const scale = {
  getVisibleLogicalRange: () => visible,
  setVisibleLogicalRange: range => { visible = range; },
  scrollToRealTime: () => { scrolls++; visible = { from: 0, to: bars.length + 5 }; },
};
const series = { setData: data => { bars = data; }, removePriceLine() {}, createPriceLine() {} };
const fakeReact = {
  useState(value) { const index = cursor++; hooks[index] ??= { value }; return [hooks[index].value, () => {}]; },
  useRef(value) { const index = cursor++; return hooks[index] ??= { current: value }; },
  useMemo(fn, deps) { const index = cursor++; const old = hooks[index]; if (!old || deps.some((d, i) => d !== old.deps[i])) hooks[index] = { value: fn(), deps }; return hooks[index].value; },
  useEffect(fn, deps) { const index = cursor++; const old = hooks[index]; if (!old || deps.some((d, i) => d !== old.deps[i])) { pending.push(() => { old?.cleanup?.(); hooks[index] = { deps, cleanup: fn() }; }); } },
};
function load(relative, dependencies = {}) {
  const module = { exports: {} };
  const source = fs.readFileSync(path.join(__dirname, '../src', relative), 'utf8');
  const compiled = ts.transpileModule(source, { compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
  vm.runInNewContext(compiled, { module, exports: module.exports, require: name => dependencies[name] ?? require(name), ResizeObserver: class { observe() {} disconnect() {} } });
  return module.exports;
}
const { normalizeCandles } = load('lib/chartData.ts');
const Chart = load('components/charts/CandleChart.tsx', {
  react: fakeReact,
  'react/jsx-runtime': { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }) },
  '@/lib/chartData': { normalizeCandles },
  'lightweight-charts': { ColorType: {}, CrosshairMode: {}, LineStyle: {}, createChart: () => ({
    timeScale: () => scale, addCandlestickSeries: () => series,
    addHistogramSeries: () => ({ setData() {} }), priceScale: () => ({ applyOptions() {} }),
    applyOptions() {}, remove() {},
  }) },
}).default;
function render(candles) {
  cursor = 0; pending = [];
  const result = Chart({ candles, timeframe: 'day', symbol: 'RELIANCE' });
  hooks[1].current ??= { clientWidth: 800 };
  pending.forEach(effect => effect());
  return result;
}
const bar = date => ({ date, open: 100, high: 110, low: 90, close: 105, volume: 10 });
render([bar('2026-10-08'), bar('2026-10-09')]);
assert.ok(visible.to >= 1);
const updated = render([bar('2026-10-08'), bar('2026-10-09'), bar('2026-10-12')]);
assert.equal(bars.at(-1).time, '2026-10-12');
assert.equal(scrolls, 1, 'Late session arrival must follow the newest candle');
assert.ok(JSON.stringify(updated).includes('2026-10-12'));
visible = { from: 0, to: 0 }; // Reader deliberately pans into older history.
render([bar('2026-10-08'), bar('2026-10-09'), bar('2026-10-12'), bar('2026-10-13')]);
assert.equal(scrolls, 1, 'Polling must preserve a deliberately panned viewport');
console.log('Chart lifecycle checks passed: delayed session, latest label, manual pan preservation.');
