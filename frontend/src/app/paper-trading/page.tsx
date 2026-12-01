"use client";
import { useRef, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import Link from "next/link";
import { api, endpoints } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import { buildManualOrder, type ManualTicket } from "@/lib/paperOrder";
import PageHeader from "@/components/ui/PageHeader";
import { useTradingStore } from "@/store/tradingStore";
import type { Stock } from "@/types/stock";

type Position = { symbol: string; qty: number; avg_price: number; current_price: number; unrealized_pnl: number; stop_loss?: number; target_price?: number };
type Snapshot = { cash: number; equity: number; unrealized_pnl: number; realized_pnl: number; positions: Position[] };
type Order = { order_id: string; symbol: string; side: string; order_type: string; quantity: number; requested_price?: number; executed_price?: number; executed_qty: number; status: string; fees?: number; reject_reason?: string };
type Trade = { trade_id: string; symbol: string; qty: number; entry_price: number; exit_price: number; net_pnl: number; fees?: number; reason: string };
function errorText(error: unknown): string { if (isAxiosError(error) && typeof error.response?.data?.detail === "string") return error.response.data.detail; return error instanceof Error ? error.message : "Request failed"; }

export default function PaperTrading() {
  const qc = useQueryClient();
  const submitting = useRef(false);
  const closing = useRef(false);
  const [ticket, setTicket] = useState<ManualTicket>({ symbol: "RELIANCE", side: "BUY", quantity: "1", orderType: "market", price: "", stop: "", target: "" });
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const universe = useQuery<{ stocks: Stock[] }>({ queryKey: ["universe"], queryFn: async () => (await api.get(endpoints.universe)).data, staleTime: 60000 });
  const portfolio = useQuery<Snapshot>({ queryKey: ["portfolio", "manual"], queryFn: async () => (await api.get(endpoints.paperPortfolio("manual"))).data, refetchInterval: 5000 });
  const orders = useQuery<{ orders: Order[] }>({ queryKey: ["orders", "manual"], queryFn: async () => (await api.get(endpoints.paperOrders("manual"))).data, refetchInterval: 5000 });
  const history = useQuery<{ trades: Trade[] }>({ queryKey: ["history", "manual"], queryFn: async () => (await api.get(endpoints.paperHistory("manual"))).data, refetchInterval: 15000 });
  const perf = useQuery({ queryKey: ["performance", "manual"], queryFn: async () => (await api.get(endpoints.paperPerformance("manual"))).data, refetchInterval: 15000 });
  const normalizedSymbol = ticket.symbol.trim().toUpperCase();
  const quote = useTradingStore(s => s.quotes[normalizedSymbol]);
  const positions = portfolio.data?.positions ?? [];
  const holding = positions.find(p => p.symbol === normalizedSymbol);
  const reference = quote?.price ?? holding?.current_price;
  const entry = ticket.orderType === "limit" ? Number(ticket.price) : reference;
  const notional = entry && Number(ticket.quantity) > 0 ? entry * Number(ticket.quantity) : undefined;
  const risk = ticket.side === "BUY" && entry && Number(ticket.stop) > 0 && Number(ticket.stop) < entry ? (entry - Number(ticket.stop)) * Number(ticket.quantity) : undefined;
  const refresh = () => Promise.all(["portfolio", "orders", "history", "performance"].map(key => qc.invalidateQueries({ queryKey: [key, "manual"] })));
  const trade = useMutation({ mutationFn: async (payload: ReturnType<typeof buildManualOrder>) => (await api.post<Order>(endpoints.paperTrade("manual"), payload)).data,
    onSuccess: data => { setMessage({ error: data.status === "REJECTED", text: `${data.status}: ${data.executed_qty ?? 0}/${data.quantity ?? ticket.quantity} shares executed at ${fmt.price(data.executed_price)}. Fees ${fmt.inr(data.fees)}${data.reject_reason ? ` / ${data.reject_reason}` : ""}` }); void refresh(); },
    onError: error => setMessage({ error: true, text: errorText(error) }),
  });
  const close = useMutation({ mutationFn: async (symbol: string) => (await api.post<Order>(endpoints.paperClose("manual", symbol))).data,
    onSuccess: data => { setMessage({ error: data.status === "REJECTED", text: `Close ${data.status}: ${data.executed_qty ?? 0} shares at ${fmt.price(data.executed_price)}` }); void refresh(); },
    onError: error => setMessage({ error: true, text: errorText(error) }),
  });
  const submit = async () => {
    if (submitting.current) return;
    submitting.current = true;
    try { const payload = buildManualOrder(ticket, (universe.data?.stocks ?? []).map(s => s.symbol), reference, holding?.qty); await trade.mutateAsync(payload); }
    catch (error) { setMessage({ error: true, text: errorText(error) }); }
    finally { submitting.current = false; }
  };
  const closePosition = async (symbol: string) => { if (closing.current) return; closing.current = true; try { await close.mutateAsync(symbol); } catch {} finally { closing.current = false; } };
  const update = (key: keyof ManualTicket, value: string) => setTicket(t => ({ ...t, [key]: value }));
  return <>
    <PageHeader title="Manual paper desk" subtitle="Simulated execution / Sell reduces existing holdings" actions={<span className="tag">PAPER ONLY</span>} />
    {message && <div role={message.error ? "alert" : "status"} className={`status-line ${message.error ? "panel-error" : ""}`}>{message.text}</div>}
    <div className="stats-strip">{[["Equity", portfolio.data?.equity], ["Cash", portfolio.data?.cash], ["Unrealized P&L", portfolio.data?.unrealized_pnl], ["Realized P&L", portfolio.data?.realized_pnl]].map(([label, value]) => <div className="stat-cell" key={label}><div className="stat-label">{label}</div><div className="value mono">{fmt.inr(typeof value === "number" ? value : undefined)}</div></div>)}</div>
    {perf.data?.total_trades > 0 && <div className="status-line mono muted">{perf.data.total_trades} closed trades | Win rate {fmt.pct(perf.data.win_rate * 100)} | Profit factor {fmt.price(perf.data.profit_factor)} | Max drawdown {fmt.pct(perf.data.max_drawdown_pct)}</div>}
    <div className="desk-grid"><div className="desk-stack">
      <section className="panel"><div className="panel-header">Open positions <span className="muted">{positions.length} holdings</span></div>{portfolio.isLoading ? <div className="panel-state">Loading portfolio...</div> : portfolio.isError ? <div className="panel-state panel-error">Portfolio unavailable</div> : !positions.length ? <div className="panel-state">No open positions</div> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Symbol</th><th className="numeric">Qty</th><th className="numeric">Average</th><th className="numeric">Mark</th><th className="numeric">P&L</th><th className="numeric">Stop / target</th><th>Action</th></tr></thead><tbody>{positions.map(p => <tr key={p.symbol}><td className="mono"><Link href={`/stock/${p.symbol}`}>{p.symbol}</Link></td><td className="numeric">{p.qty}</td><td className="numeric">{fmt.price(p.avg_price)}</td><td className="numeric">{fmt.price(p.current_price)}</td><td className={`numeric ${p.unrealized_pnl >= 0 ? "price-up" : "price-down"}`}>{fmt.inr(p.unrealized_pnl)}</td><td className="numeric">{fmt.price(p.stop_loss)} / {fmt.price(p.target_price)}</td><td><button className="btn-ghost" disabled={close.isPending} onClick={() => closePosition(p.symbol)}>Close</button></td></tr>)}</tbody></table></div>}</section>
      <section className="panel"><div className="panel-header">Order blotter <span className="muted">Latest 100</span></div>{orders.isError ? <div className="panel-state panel-error">Orders unavailable</div> : !orders.data?.orders.length ? <div className="panel-state">{orders.isLoading ? "Loading orders..." : "No orders"}</div> : <div className="table-scroll" style={{ maxHeight: 300 }}><table className="data-table"><thead><tr><th>Symbol</th><th>Side / type</th><th className="numeric">Requested</th><th className="numeric">Filled</th><th className="numeric">Fill price</th><th className="numeric">Fees</th><th>Status</th></tr></thead><tbody>{orders.data.orders.map(o => <tr key={o.order_id}><td className="mono">{o.symbol}</td><td>{o.side} / {o.order_type}</td><td className="numeric">{o.quantity}</td><td className="numeric">{o.executed_qty}</td><td className="numeric">{fmt.price(o.executed_price)}</td><td className="numeric">{fmt.price(o.fees)}</td><td title={o.reject_reason}>{o.status}</td></tr>)}</tbody></table></div>}</section>
      <section className="panel"><div className="panel-header">Closed trade audit <a className="btn-ghost" style={{ marginLeft: "auto" }} href={api.getUri({ url: endpoints.paperExport("manual") })} target="_blank" rel="noreferrer">CSV</a></div>{history.isError ? <div className="panel-state panel-error">History unavailable</div> : !history.data?.trades.length ? <div className="panel-state">{history.isLoading ? "Loading history..." : "No closed trades"}</div> : <div className="table-scroll" style={{ maxHeight: 300 }}><table className="data-table"><thead><tr><th>Symbol</th><th className="numeric">Qty</th><th className="numeric">Entry</th><th className="numeric">Exit</th><th className="numeric">Net P&L</th><th>Reason</th></tr></thead><tbody>{history.data.trades.map(t => <tr key={t.trade_id}><td className="mono">{t.symbol}</td><td className="numeric">{t.qty}</td><td className="numeric">{fmt.price(t.entry_price)}</td><td className="numeric">{fmt.price(t.exit_price)}</td><td className={`numeric ${t.net_pnl >= 0 ? "price-up" : "price-down"}`}>{fmt.inr(t.net_pnl)}</td><td>{t.reason}</td></tr>)}</tbody></table></div>}</section>
    </div><section className="panel"><div className="panel-header">Manual order ticket</div><form style={{ padding: 12 }} onSubmit={event => { event.preventDefault(); void submit(); }}>
      <fieldset disabled={trade.isPending} style={{ margin: 0, padding: 0, border: 0 }}>
        <div className="toolbar">{(["BUY", "SELL"] as const).map(side => <button key={side} type="button" data-side={side} aria-pressed={ticket.side === side} onClick={() => update("side", side)}>{side === "SELL" ? "SELL HOLDING" : "BUY"}</button>)}</div>
        <div className="order-field"><label htmlFor="paper-symbol">Symbol</label><input id="paper-symbol" list="paper-universe" value={ticket.symbol} onChange={event => update("symbol", event.target.value.toUpperCase())} autoComplete="off" required /><datalist id="paper-universe">{universe.data?.stocks.map(s => <option key={s.symbol} value={s.symbol}>{s.name}</option>)}</datalist></div>
        <div className="order-field"><label htmlFor="paper-type">Order type</label><select id="paper-type" value={ticket.orderType} onChange={event => update("orderType", event.target.value)}><option value="market">Market simulation</option><option value="limit">Limit simulation</option></select></div>
        <div className="order-field"><label htmlFor="paper-quantity">Quantity {ticket.side === "SELL" ? `/ owned ${holding?.qty ?? 0}` : ""}</label><input id="paper-quantity" inputMode="numeric" value={ticket.quantity} onChange={event => update("quantity", event.target.value)} required /></div>
        {ticket.orderType === "limit" && <div className="order-field"><label htmlFor="paper-limit">Limit price</label><input id="paper-limit" inputMode="decimal" value={ticket.price} onChange={event => update("price", event.target.value)} required /></div>}
        {ticket.side === "BUY" && ([['stop', 'Stop loss (optional)'], ['target', 'Target (optional)']] as const).map(([key, label]) => <div className="order-field" key={key}><label htmlFor={`paper-${key}`}>{label}</label><input id={`paper-${key}`} inputMode="decimal" value={ticket[key]} onChange={event => update(key, event.target.value)} /></div>)}
        <div className="ticket-summary"><span className="muted">Reference / source</span><span className="mono">{fmt.price(reference)} / {quote ? "stream receipt" : holding ? "portfolio mark" : "unavailable"}</span><span className="muted">Estimated notional</span><span className="mono">{fmt.inr(notional)}</span><span className="muted">Stop risk before fees</span><span className="mono">{fmt.inr(risk)}</span></div>
        <p className="muted" style={{ fontSize: 10, lineHeight: 1.6 }}>The simulator uses its buffered or stored price for market fills. Limit simulations fill at the requested price; exchange matching is not simulated. Final fees and execution are reported above.</p>
        <button type="submit" className="btn-primary" disabled={trade.isPending || universe.isLoading || universe.isError || portfolio.isError || portfolio.isLoading} style={{ width: "100%", marginTop: 12, color: ticket.side === "BUY" ? "var(--up)" : "var(--down)", borderColor: "currentColor" }}>{trade.isPending ? "Submitting..." : `Submit paper ${ticket.side.toLowerCase()}`}</button>
      </fieldset>
    </form></section></div>
  </>;
}
