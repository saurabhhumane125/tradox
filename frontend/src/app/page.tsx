"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowUpRight, ArrowRight, CalendarDays } from "lucide-react";
import { api, endpoints } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import PriceTick from "@/components/ui/PriceTick";
import { useTradingStore } from "@/store/tradingStore";
import type { ScreenerResponse } from "@/types/screener";
import type { Stock } from "@/types/stock";

type Article = { id: number; title: string; source: string; url?: string; sentiment_score?: number | null };
type Sector = { sector: string; pct_change_1d?: number | null };
type Event = { id: number; event_date: string; event_type: string; symbol?: string };
type Flow = { signal: { available?: boolean; date?: string; fii_net_cr?: number | null; dii_net_cr?: number | null; signal?: string } };
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const changeTone = (value: unknown) => !finite(value) ? "muted" : value > 0 ? "price-up" : value < 0 ? "price-down" : "muted";

export default function Dashboard() {
  const [side, setSide] = useState<"BUY" | "SELL" | "HOLD">("BUY");
  const universe = useQuery<{ total: number; stocks: Stock[] }>({ queryKey: ["universe"], queryFn: async () => (await api.get(endpoints.universe)).data, staleTime: 60000 });
  const signals = useQuery<ScreenerResponse>({ queryKey: [`screener-day-${side.toLowerCase()}`], queryFn: async () => (await api.get(endpoints.screener("day", side))).data, refetchInterval: 30000 });
  const news = useQuery<{ count: number; items: Article[] }>({ queryKey: ["news-recent-6"], queryFn: async () => (await api.get(endpoints.newsRecent(6))).data, refetchInterval: 60000 });
  const health = useQuery({ queryKey: ["health"], queryFn: async () => (await api.get(endpoints.health)).data, refetchInterval: 10000 });
  const flow = useQuery<Flow>({ queryKey: ["fii-dii-latest"], queryFn: async () => (await api.get("/fii-dii/latest")).data, refetchInterval: 300000 });
  const sectors = useQuery<{ sectors: Sector[] }>({ queryKey: ["sector-latest"], queryFn: async () => (await api.get("/sector/latest")).data, refetchInterval: 300000 });
  const events = useQuery<{ events: Event[] }>({ queryKey: ["events-upcoming"], queryFn: async () => (await api.get("/events/upcoming?days=7")).data, refetchInterval: 600000 });
  const streamState = useTradingStore(store => store.streamState);
  const flowSignal = flow.data?.signal;
  const rows = signals.data?.results.slice(0, 8) ?? [];
  const showStops = rows.some(row => finite(row.stop_loss));
  const names = new Map((universe.data?.stocks ?? []).map(stock => [stock.symbol, stock.name]));
  const modelDates = rows.map(row => (row.predicted_at || row.created_at || "").slice(0, 10)).filter(Boolean).sort();
  const sectorRows = sectors.data?.sectors.slice(0, 6) ?? [];
  const sectorScale = Math.max(1, ...sectorRows.map(sector => finite(sector.pct_change_1d) ? Math.abs(sector.pct_change_1d) : 0));

  return <div className="overview-desk">
    <header className="overview-hero">
      <div className="overview-introduction">
        <div className="overview-eyebrow"><span /> TRADOX / MARKET INTELLIGENCE</div>
        <h1>Clarity before<br />every <span>trade.</span></h1>
        <p>Your research desk for Indian equities.</p>
        <div className="overview-actions"><Link href="/screener" className="btn-primary">Explore signals <ArrowUpRight size={14} /></Link><Link href="/paper-trading" className="overview-text-link">Open paper desk <ArrowRight size={13} /></Link></div>
      </div>
      <aside className="overview-snapshot" aria-label="Research snapshot">
        <div className="overview-snapshot-label">NSE EQUITIES <span>RESEARCH SNAPSHOT</span></div>
        <div className="overview-snapshot-metrics"><div><span className="overview-metric-value mono">{universe.data?.total ?? "—"}</span><span className="overview-metric-label">Stocks in universe</span></div><div><span className="overview-metric-value mono">{signals.data?.count ?? "—"}</span><span className="overview-metric-label">Stored {side.toLowerCase()} signals</span></div><div><span className="overview-metric-value mono">{news.data?.count ?? "—"}</span><span className="overview-metric-label">News / last 6h</span></div></div>
        <div className="overview-connection"><span className={health.isError ? "price-down" : health.data ? "muted" : "muted"}><span className="status-dot" /> API {health.isError ? "offline" : health.data ? "online" : "checking"}</span><span className="muted">Transport: {streamState}</span></div>
        <div className="overview-snapshot-note">Daily models · Manual paper execution</div>
      </aside>
    </header>

    <section className="overview-flow" aria-label="Institutional cash flow">
      <div className="overview-flow-caption"><span>Institutional pulse</span><small>{flowSignal?.date || "Date unavailable"} / cash market</small></div>
      {flowSignal?.available ? <>
        <div className="overview-flow-reading"><span className="muted">FII</span><strong className={`mono ${changeTone(flowSignal.fii_net_cr)}`}>{fmt.inr(flowSignal.fii_net_cr)}<small> cr</small></strong></div>
        <div className="overview-flow-reading"><span className="muted">DII</span><strong className={`mono ${changeTone(flowSignal.dii_net_cr)}`}>{fmt.inr(flowSignal.dii_net_cr)}<small> cr</small></strong></div>
        <div className="overview-flow-regime"><span className={flowSignal.signal?.includes("BULL") ? "signal-buy" : flowSignal.signal?.includes("BEAR") ? "signal-sell" : "signal-hold"}>{flowSignal.signal || "UNAVAILABLE"}</span><small>Reported regime</small></div>
      </> : <div className={`overview-flow-empty ${flow.isError ? "price-down" : "muted"}`}>{flow.isError ? "Institutional flow unavailable" : flow.isLoading ? "Loading institutional context…" : "No institutional flow available"}</div>}
    </section>

    <div className="overview-workspace">
      <div className="overview-research">
        <section className="overview-signal-panel" aria-label="Daily signal watch">
          <div className="overview-section-heading"><div><span className="overview-section-kicker">RESEARCH</span><h2>Signal watch</h2></div><Link className="overview-text-link" href="/screener">Full screener <ArrowUpRight size={13} /></Link></div>
          <div className="overview-signal-toolbar"><div className="overview-signal-tabs" role="group" aria-label="Daily signal direction">{(["BUY", "SELL", "HOLD"] as const).map(signal => <button key={signal} type="button" data-side={signal} aria-pressed={side === signal} onClick={() => setSide(signal)}>{signal === "BUY" ? "Buy setups" : signal === "SELL" ? "Sell setups" : "Hold"}</button>)}</div><span className="muted mono">1D / {signals.data?.count ?? "—"} candidates</span></div>
          {signals.isLoading ? <div className="panel-state">Loading research candidates…</div> : signals.isError ? <div className="panel-state panel-error">Signals unavailable <button className="btn-ghost" onClick={() => { void signals.refetch(); }}>Retry</button></div> : !rows.length ? <div className="panel-state">No stored {side.toLowerCase()} signals available</div> : <div className="table-scroll"><table className="data-table overview-signal-table"><thead><tr><th>Instrument</th><th className="numeric">Quote / basis</th><th className="numeric">Target</th>{showStops && <th className="numeric">Stop</th>}<th className="numeric">Model score</th><th className="numeric">R:R</th></tr></thead><tbody>{rows.map(row => <tr key={row.symbol}>
            <td><Link className="overview-instrument mono" href={`/stock/${encodeURIComponent(row.symbol)}`}>{row.symbol} <ArrowUpRight size={11} /></Link><span className="overview-company">{names.get(row.symbol) || "NSE equity"}</span></td>
            <td className="numeric"><PriceTick symbol={row.symbol} fallback={row.current_price} /></td><td className="numeric">{fmt.price(row.target_price)}</td>{showStops && <td className="numeric muted">{fmt.price(row.stop_loss)}</td>}
            <td className="numeric"><span className="mono">{finite(row.confidence) ? `${row.confidence.toFixed(0)} / 100` : "—"}</span><div className="overview-score-track">{finite(row.confidence) && <span style={{ width: `${Math.min(100, Math.max(0, row.confidence))}%` }} />}</div></td><td className="numeric muted">{finite(row.risk_reward) ? `${row.risk_reward.toFixed(1)}x` : "—"}</td>
          </tr>)}</tbody></table></div>}
          <div className="overview-table-note"><span>Heuristic scores · Targets use stored model prices.</span><span className="mono">Model date {modelDates.at(-1) || "—"}</span></div>
        </section>

        <section className="overview-sector-panel" aria-label="Sector pulse"><div className="overview-section-heading"><div><span className="overview-section-kicker">MARKET CONTEXT</span><h2>Sector pulse</h2></div><span className="muted">Reported 1D change</span></div>
          {sectors.isError ? <div className="panel-state panel-error">Sector observations unavailable</div> : !sectorRows.length ? <div className="panel-state">{sectors.isLoading ? "Loading sector observations…" : "No sector observations available"}</div> : <div className="overview-sector-grid">{sectorRows.map(sector => {
            const change = sector.pct_change_1d;
            const width = finite(change) ? Math.abs(change) / sectorScale * 45 : 0;
            return <div className="overview-sector" key={sector.sector}><div><span>{sector.sector}</span><span className={`mono ${changeTone(change)}`}>{fmt.pct(change)}</span></div><div className="overview-sector-track"><i />{finite(change) && <span style={{ left: change < 0 ? `${50 - width}%` : "50%", width: `${width}%`, background: change < 0 ? "var(--down)" : "var(--up)" }} />}</div></div>;
          })}</div>}
        </section>
      </div>

      <aside className="overview-context">
        <section className="overview-news-panel"><div className="overview-section-heading"><div><span className="overview-section-kicker">THE CONTEXT</span><h2>News wire</h2></div><Link href="/news" className="overview-text-link" aria-label="Open all news"><ArrowUpRight size={16} /></Link></div>
          {news.isError ? <div className="panel-state panel-error">News wire unavailable</div> : !news.data?.items.length ? <div className="panel-state">{news.isLoading ? "Loading the news wire…" : "No recent articles"}</div> : <div>{news.data.items.slice(0, 4).map((article, index) => <article className={`overview-headline${index === 0 ? " is-lead" : ""}`} key={article.id}>
            <div className="overview-headline-meta"><span>{article.source.replaceAll("_", " ")}</span><span className={changeTone(article.sentiment_score)}>{fmt.sentiment(article.sentiment_score)}</span></div>
            <h3>{article.url && /^https?:\/\//i.test(article.url) ? <a href={article.url} target="_blank" rel="noreferrer">{article.title}</a> : article.title}</h3>
          </article>)}</div>}
          <Link className="overview-wire-footer" href="/news">Read the market wire <ArrowRight size={13} /></Link>
        </section>

        <section className="overview-calendar"><div className="overview-section-heading"><div><span className="overview-section-kicker">NEXT 7 DAYS</span><h2><CalendarDays size={15} /> On the calendar</h2></div></div>
          {events.isError ? <p className="overview-calendar-empty price-down">Calendar unavailable</p> : !events.data?.events.length ? <p className="overview-calendar-empty muted">{events.isLoading ? "Loading scheduled events…" : "No scheduled events in this window."}</p> : events.data.events.slice(0, 4).map(event => <div className="overview-calendar-row" key={event.id}><time className="mono muted" dateTime={event.event_date}>{event.event_date.slice(0, 10)}</time><span>{event.event_type.replaceAll("_", " ")}{event.symbol && <small className="mono">{event.symbol}</small>}</span></div>)}
        </section>
      </aside>
    </div>

    <footer className="overview-footer"><span>TRADOX <span className="muted">/ Research with intent.</span></span><Link href="/audit">Review the forecast audit <ArrowUpRight size={12} /></Link></footer>
  </div>;
}
