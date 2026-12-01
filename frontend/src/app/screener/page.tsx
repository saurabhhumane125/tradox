"use client";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api, endpoints } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import PageHeader from "@/components/ui/PageHeader";
import PriceTick from "@/components/ui/PriceTick";
import type { ScreenerResponse } from "@/types/screener";
import RefreshButton from "@/components/ui/RefreshButton";

type SortKey = "symbol" | "confidence" | "risk_reward" | "current_price";
export default function Screener() {
  const [mode, setMode] = useState<"swing" | "intraday">("swing");
  const [intraday, setIntraday] = useState("5minute");
  const [signal, setSignal] = useState("BUY");
  const [search, setSearch] = useState("");
  const [minConfidence, setMinConfidence] = useState(0);
  const [sort, setSort] = useState<{ key: SortKey; descending: boolean }>({ key: "confidence", descending: true });
  const timeframe = mode === "swing" ? "day" : intraday;
  const query = useQuery<ScreenerResponse>({ queryKey: ["screener", timeframe, signal], queryFn: async () => (await api.get(endpoints.screener(timeframe, signal))).data, refetchInterval: 30000 });
  const rows = useMemo(() => (query.data?.results ?? []).filter(r => r.symbol.toLowerCase().includes(search.trim().toLowerCase()) && (r.confidence ?? 0) >= minConfidence).slice().sort((a, b) => {
    const left = a[sort.key]; const right = b[sort.key];
    const value = typeof left === "string" && typeof right === "string" ? left.localeCompare(right) : Number(left ?? 0) - Number(right ?? 0);
    return sort.descending ? -value : value;
  }), [query.data, search, minConfidence, sort]);
  const toggleSort = (key: SortKey) => setSort(s => ({ key, descending: s.key === key ? !s.descending : key !== "symbol" }));
  const sortedHeader = (label: string, key: SortKey) => <th aria-sort={sort.key === key ? sort.descending ? "descending" : "ascending" : "none"}><button onClick={() => toggleSort(key)}>{label} {sort.key === key ? sort.descending ? "v" : "^" : ""}</button></th>;
  return <>
    <PageHeader title="Signal screener" subtitle="Find a research candidate. Filter, compare and inspect the model basis." actions={<RefreshButton fetching={query.isFetching} onRefresh={() => { void query.refetch(); }} />} />
    <div className="toolbar"><label className="muted" htmlFor="screener-search">Symbol</label><input id="screener-search" className="mono" value={search} onChange={e => setSearch(e.target.value)} placeholder="Filter universe..." />
      {(["swing", "intraday"] as const).map(m => <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>{m.toUpperCase()}</button>)}
      {mode === "intraday" && <select aria-label="Intraday timeframe" value={intraday} onChange={e => setIntraday(e.target.value)}>{["1minute", "5minute", "15minute", "30minute"].map(tf => <option key={tf} value={tf}>{tf.replace("minute", "m")}</option>)}</select>}
      {['BUY', 'SELL', 'HOLD'].map(s => <button key={s} aria-pressed={signal === s} onClick={() => setSignal(s)}>{s}</button>)}
      <label className="muted" htmlFor="min-confidence">Min model score / 100</label><input id="min-confidence" type="number" min={0} max={100} value={minConfidence} onChange={e => setMinConfidence(Math.min(100, Math.max(0, Number(e.target.value) || 0)))} style={{ width: 64 }} />
    </div>
    <section className="panel"><div className="panel-header">{timeframe === "day" ? "Daily" : timeframe.replace("minute", "m")} / {signal} <span className="muted">{rows.length} shown / {query.data?.count ?? 0} returned | Fetched {query.dataUpdatedAt ? fmt.time(new Date(query.dataUpdatedAt).toISOString()) : "--"} IST</span></div>
      {query.isLoading ? <div className="panel-state">Loading signals...</div> : query.isError ? <div className="panel-state panel-error">Screener unavailable. Retry with Refresh.</div> : !rows.length ? <div className="panel-state">No signals match these filters</div> : <div className="table-scroll"><table className="data-table"><thead><tr>{sortedHeader("Symbol", "symbol")}<th>Quote / basis</th>{sortedHeader("Model price", "current_price")}<th className="numeric">Target</th><th className="numeric">Stop</th>{sortedHeader("R:R", "risk_reward")}{sortedHeader("Model score", "confidence")}<th>Risk</th><th>Signal</th><th>Prediction time</th></tr></thead><tbody>{rows.map(row => <tr key={row.symbol}><td className="mono"><Link href={`/stock/${row.symbol}`}>{row.symbol}</Link></td><td><PriceTick symbol={row.symbol} fallback={row.current_price} /></td><td className="numeric">{fmt.price(row.current_price)}</td><td className="numeric">{fmt.price(row.target_price)}</td><td className="numeric">{fmt.price(row.stop_loss)}</td><td className="numeric">{row.risk_reward?.toFixed(2) ?? "--"}x</td><td className="numeric">{typeof row.confidence !== "number" || !Number.isFinite(row.confidence) ? "--" : `${row.confidence.toFixed(1)} / 100`}</td><td>{row.risk_level ?? "--"}</td><td><span className={row.signal === "BUY" ? "signal-buy" : row.signal === "SELL" ? "signal-sell" : "signal-hold"}>{row.signal}</span></td><td className="mono muted">{row.predicted_at ?? row.created_at ?? "--"}</td></tr>)}</tbody></table></div>}
    </section>
  </>;
}
