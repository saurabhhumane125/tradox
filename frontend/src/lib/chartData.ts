export interface SourceCandle { date?: string; datetime?: string; open: number; high: number; low: number; close: number; volume: number }
export interface NormalizedCandle { time: string | number; open: number; high: number; low: number; close: number; volume: number }
export function normalizeCandles(candles: SourceCandle[], timeframe: string): NormalizedCandle[] {
  const unique = new Map<string | number, NormalizedCandle>();
  for (const c of candles) {
    if (![c.open, c.high, c.low, c.close].every(v => typeof v === "number" && Number.isFinite(v) && v > 0)) continue;
    if (c.high < Math.max(c.open, c.close, c.low) || c.low > Math.min(c.open, c.close, c.high)) continue;
    const raw = timeframe === "day" ? c.date || c.datetime || "" : c.datetime || c.date || "";
    let time: string | number;
    if (timeframe === "day") {
      const day = raw.slice(0, 10);
      const parsed = new Date(day);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== day) continue;
      time = day;
    } else {
      // NSE naive datetimes represent IST, independent of the viewer's timezone.
      const stamp = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(raw) ? raw : `${raw.replace(" ", "T")}+05:30`;
      time = Math.floor(Date.parse(stamp) / 1000);
      if (!Number.isFinite(time)) continue;
    }
    unique.set(time, { time, open: c.open, high: c.high, low: c.low, close: c.close, volume: Number.isFinite(c.volume) && c.volume >= 0 ? c.volume : 0 });
  }
  return [...unique.values()].sort((a, b) => a.time < b.time ? -1 : a.time > b.time ? 1 : 0);
}
