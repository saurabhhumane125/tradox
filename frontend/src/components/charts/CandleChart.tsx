"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { createChart, ColorType, CrosshairMode, LineStyle, type IChartApi, type ISeriesApi, type IPriceLine, type Time } from "lightweight-charts";
import { normalizeCandles, type SourceCandle } from "@/lib/chartData";
import type { Prediction } from "@/types/prediction";

function chartTime(time: Time, intraday = false): string {
  if (typeof time === "number") return new Date(time * 1000).toLocaleString("en-GB", {
    timeZone: "Asia/Kolkata", ...(intraday ? { hour: "2-digit", minute: "2-digit", hour12: false } : { day: "2-digit", month: "short" }),
  });
  return typeof time === "string" ? time : `${time.year}-${String(time.month).padStart(2, "0")}-${String(time.day).padStart(2, "0")}`;
}

export default function CandleChart({ candles, timeframe, prediction, symbol, atr }: { candles: SourceCandle[]; timeframe: string; prediction?: Prediction; symbol?: string; atr?: number }) {
  const [riskView, setRiskView] = useState<"engine" | "atr">("atr");
  const container = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volume = useRef<ISeriesApi<"Histogram"> | null>(null);
  const lines = useRef<IPriceLine[]>([]);
  const fitted = useRef(false);
  const previousCount = useRef(0);
  const previousLast = useRef<string | number | null>(null);
  const data = useMemo(() => normalizeCandles(candles, timeframe), [candles, timeframe]);
  useEffect(() => {
    if (!container.current) return;
    const instance = createChart(container.current, {
      layout: { background: { type: ColorType.Solid, color: "#0E131A" }, textColor: "#8A99A8", fontFamily: "JetBrains Mono, Consolas, monospace", fontSize: 11 },
      grid: { vertLines: { color: "#161C24" }, horzLines: { color: "#161C24" } },
      crosshair: { mode: CrosshairMode.Normal },
      localization: { timeFormatter: (time: Time) => chartTime(time, timeframe !== "day") },
      rightPriceScale: { borderColor: "#161C24", scaleMargins: { top: .08, bottom: .22 } },
      timeScale: { borderColor: "#161C24", rightOffset: 6, timeVisible: timeframe !== "day", secondsVisible: false, tickMarkFormatter: (time: Time, type: number) => chartTime(time, type >= 3) },
      width: container.current.clientWidth, height: 420,
    });
    chart.current = instance;
    series.current = instance.addCandlestickSeries({ upColor: "#00E676", downColor: "#FF1744", borderVisible: false, wickUpColor: "#00E676", wickDownColor: "#FF1744" });
    volume.current = instance.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "volume" });
    instance.priceScale("volume").applyOptions({ scaleMargins: { top: .82, bottom: 0 } });
    fitted.current = false;
    previousCount.current = 0;
    previousLast.current = null;
    lines.current = [];
    const observer = new ResizeObserver(() => { if (container.current) instance.applyOptions({ width: container.current.clientWidth }); });
    observer.observe(container.current);
    return () => { observer.disconnect(); instance.remove(); chart.current = null; series.current = null; volume.current = null; lines.current = []; };
  }, [timeframe, symbol]);
  useEffect(() => {
    const scale = chart.current?.timeScale();
    const visible = scale?.getVisibleLogicalRange();
    const wasFollowing = visible != null && visible.to >= previousCount.current - 1.5;
    const last = data.at(-1)?.time ?? null;
    series.current?.setData(data.map(({ time, open, high, low, close }) => ({ time: time as Time, open, high, low, close })));
    volume.current?.setData(data.map(c => ({ time: c.time as Time, value: c.volume, color: c.close >= c.open ? "#00E67640" : "#FF174440" })));
    if (data.length && (!fitted.current || (previousCount.current <= 1 && data.length > 1))) {
      scale?.setVisibleLogicalRange({ from: Math.max(0, data.length - 100), to: data.length - 1 + 6 });
      fitted.current = true;
    } else if (wasFollowing && (last !== previousLast.current || data.length !== previousCount.current)) {
      scale?.scrollToRealTime();
    }
    previousCount.current = data.length;
    previousLast.current = last;
  }, [data, timeframe, symbol]);
  useEffect(() => {
    const candleSeries = series.current;
    if (!candleSeries) return;
    lines.current.forEach(line => candleSeries.removePriceLine(line));
    lines.current = [];
    if (!prediction) return;
    const entry = prediction.entry_zone?.[0] ?? prediction.model_price ?? prediction.current_price;
    const validAtr = typeof atr === "number" && Number.isFinite(atr) && atr > 0;
    const short = prediction.signal === "SELL" || (prediction.direction?.down ?? 0) > (prediction.direction?.up ?? 0);
    const sign = short ? -1 : 1;
    const overlays: [string, unknown, string][] = [["ENTRY", entry, "#FFC107"]];
    if (riskView === "atr") {
      if (validAtr && typeof entry === "number") overlays.push(["REF STOP 3ATR", entry - sign * 3 * atr, "#FF1744"], ["REF TARGET 6ATR", entry + sign * 6 * atr, "#00E676"]);
    } else {
      overlays.push(["ENGINE STOP", prediction.stop_loss, "#FF1744"], ["ENGINE T1", prediction.target1 ?? prediction.target_price, "#00E676"], ["ENGINE T2", prediction.target2, "#00E676"]);
    }
    for (const [title, price, color] of overlays) {
      if (typeof price === "number" && Number.isFinite(price) && price > 0) lines.current.push(candleSeries.createPriceLine({ price, color, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title }));
    }
  }, [prediction, timeframe, symbol, atr, riskView]);
  return <div><div className="toolbar" style={{ padding: "8px 12px", margin: 0 }}><button aria-pressed={riskView === "atr"} onClick={() => setRiskView("atr")}>3x / 6x ATR reference</button><button aria-pressed={riskView === "engine"} onClick={() => setRiskView("engine")}>Engine levels</button><button onClick={() => chart.current?.timeScale().scrollToRealTime()}>Latest</button><span className="mono muted" style={{ fontSize: 10 }}>Latest candle: {data.length ? chartTime(data[data.length - 1].time as Time, timeframe !== "day") : "unavailable"}{timeframe !== "day" ? " IST" : ""}</span><span className="muted" style={{ fontSize: 10 }}>{riskView === "atr" ? typeof atr === "number" && Number.isFinite(atr) && atr > 0 ? "Reference only / execution levels remain in the risk panel" : "ATR unavailable / reference overlays hidden" : "Server-provided stop and targets"}</span></div><div ref={container} style={{ width: "100%", height: 420 }} aria-label={`${symbol ?? "Stock"} price and volume chart`} />{!data.length && <div className="panel-state">No valid candles available</div>}</div>;
}
