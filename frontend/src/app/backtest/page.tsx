"use client";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import { api, endpoints } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import PageHeader from "@/components/ui/PageHeader";
import type { Stock } from "@/types/stock";
type Trade = { entry_time: string; exit_time: string; entry_price: number; exit_price: number; qty: number; gross_pnl: number; net_pnl: number; fees: number; reason: string };
type Report = { symbol: string; timeframe: string; summary: { net_pnl: number; trades: number; win_rate: number; profit_factor: number; avg_trade: number }; trades: Trade[]; final_cash?: number; final_equity?: number; report_path?: string };
export default function BacktestPage() {
  const [symbol, setSymbol] = useState("RELIANCE");
  const [timeframe, setTimeframe] = useState("day");
  const universe = useQuery<{ stocks: Stock[] }>({ queryKey: ["universe"], queryFn: async () => (await api.get(endpoints.universe)).data, staleTime: 60000 });
  const run = useMutation<Report, Error, { symbol: string; timeframe: string }>({ mutationFn: async request => (await api.get(`/backtest/run/${encodeURIComponent(request.symbol)}?timeframe=${request.timeframe}`)).data });
  const report = run.data;
  const summary = report?.summary;
  const fees = report?.trades.reduce((sum, trade) => sum + trade.fees, 0);
  return <>
    <PageHeader title="Backtest laboratory" subtitle="Historical strategy simulation / Engine-reported costs and fills" />
    <div className="toolbar"><label htmlFor="backtest-symbol" className="muted">Symbol</label><select id="backtest-symbol" className="mono" value={symbol} disabled={run.isPending || universe.isLoading || universe.isError} onChange={event => setSymbol(event.target.value)}>{universe.data?.stocks.map(s => <option key={s.symbol} value={s.symbol}>{s.symbol}</option>)}</select>{['day', '30minute', '15minute', '5minute'].map(tf => <button key={tf} disabled={run.isPending} aria-pressed={timeframe === tf} onClick={() => setTimeframe(tf)}>{tf === 'day' ? '1D' : tf.replace('minute', 'm')}</button>)}<button className="btn-primary" disabled={run.isPending || !universe.data?.stocks.length} onClick={() => run.mutate({ symbol, timeframe })}>{run.isPending ? "Running simulation..." : "Run backtest"}</button></div>
    {universe.isError && <div className="status-line panel-error">Stock universe unavailable</div>}
    {run.isError && <div className="status-line panel-error" role="alert">{isAxiosError(run.error) && typeof run.error.response?.data?.detail === "string" ? run.error.response.data.detail : run.error.message}</div>}
    {summary && report ? <>
      <div className="panel-header" style={{ marginBottom: 12 }}>Report: {report.symbol} / {report.timeframe}<span className="muted">Results retain their original run inputs</span></div>
      <div className="stats-strip">{[["Net P&L", fmt.inr(summary.net_pnl)], ["Closed trades", String(summary.trades)], ["Win rate", summary.trades ? `${(summary.win_rate * 100).toFixed(1)}%` : "No trades"], ["Total trade fees", fmt.inr(fees)]].map(([label, value]) => <div key={label} className="stat-cell"><div className="stat-label">{label}</div><div className="mono value">{value}</div></div>)}</div>
      <div className="status-line mono muted">Profit factor: {summary.profit_factor.toFixed(2)} | Average net trade: {fmt.inr(summary.avg_trade)} | Final equity: {fmt.inr(report.final_equity)}</div>
      <section className="panel"><div className="panel-header">Execution audit <span className="muted">{report.trades.length} closed trades</span></div>{!report.trades.length ? <div className="panel-state">No closed trades in this simulation</div> : <div className="table-scroll" style={{ maxHeight: 500 }}><table className="data-table"><thead><tr>{['Entry time', 'Exit time', 'Qty', 'Entry', 'Exit', 'Gross P&L', 'Fees', 'Net P&L', 'Reason'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{report.trades.map((t, i) => <tr key={`${t.entry_time}-${i}`}><td className="mono muted">{t.entry_time}</td><td className="mono muted">{t.exit_time}</td><td className="numeric">{t.qty}</td><td className="numeric">{fmt.price(t.entry_price)}</td><td className="numeric">{fmt.price(t.exit_price)}</td><td className="numeric">{fmt.inr(t.gross_pnl)}</td><td className="numeric">{fmt.price(t.fees)}</td><td className={`numeric ${t.net_pnl >= 0 ? 'price-up' : 'price-down'}`}>{fmt.inr(t.net_pnl)}</td><td>{t.reason}</td></tr>)}</tbody></table></div>}</section>
    </> : <section className="panel"><div className="panel-state">Choose a stock and timeframe to run a simulation.</div></section>}
  </>;
}
