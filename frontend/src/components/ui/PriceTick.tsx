"use client";
import { useEffect, useState } from "react";
import { useTradingStore } from "@/store/tradingStore";
import { fmt } from "@/lib/formatters";
export default function PriceTick({ symbol, fallback, fallbackSource = "MODEL" }: { symbol: string; fallback?: number; fallbackSource?: string }) {
  const quote = useTradingStore(s => s.quotes[symbol]);
  const stream = useTradingStore(s => s.streamState);
  const [now, setNow] = useState(0);
  useEffect(() => { setNow(Date.now()); const timer = setInterval(() => setNow(Date.now()), 5000); return () => clearInterval(timer); }, []);
  const stale = quote && (stream !== "connected" || now - quote.receivedAt > 15000);
  const up = quote && quote.price > quote.previous;
  const down = quote && quote.price < quote.previous;
  const useStream = quote && (!stale || fallback == null);
  return <span className="mono" title={useStream ? `Stream receipt ${new Date(quote.receivedAt).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" })}; broker tick age not verified` : `${fallbackSource}; streaming quote unavailable or stale`}>
    <span key={useStream ? quote.changedAt : 0} className={useStream && up ? "tick-up price-up" : useStream && down ? "tick-down price-down" : ""}>{fmt.price(useStream ? quote.price : fallback)}</span>
    <span style={{ fontSize: 9, marginLeft: 5, color: useStream && stale ? "var(--neutral)" : "var(--muted)" }}>{useStream ? stale ? "STALE" : "STREAM" : fallbackSource}</span>
  </span>;
}
