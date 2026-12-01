"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api, endpoints } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import PageHeader from "@/components/ui/PageHeader";
const HORIZONS = ['T+1d', 'T+3d', 'T+7d', 'T+14d', 'T+30d'];
type Stats = { total_resolved: number; directional_accuracy_pct: number; avg_error_pct: number };
type Horizon = { target: number; pred_dir: string; actual?: number | null; target_date?: string; error_pct?: number | null; status: string; correct?: number | null };
type Row = { prediction_date: string; symbol: string; start_price: number; horizons: Record<string, Horizon> };
export default function ForecastAuditPage() {
  const summary = useQuery<{ accuracy_stats: Record<string, Stats> }>({ queryKey: ["audit-summary"], queryFn: async () => (await api.get(endpoints.auditSummary)).data, refetchInterval: 30000 });
  const pivoted = useQuery<{ forecasts: Row[] }>({ queryKey: ["audit-pivoted"], queryFn: async () => (await api.get(endpoints.auditPivoted(50))).data, refetchInterval: 15000 });
  return <>
    <PageHeader title="Forecast audit" subtitle="Resolved outcomes and pending targets / T+1 to T+30" actions={<a className="btn-primary" href={api.getUri({ url: endpoints.auditExportCsv })} target="_blank" rel="noreferrer">Export CSV</a>} />
    <section className="panel" style={{ marginBottom: 12 }}><div className="panel-header">Directional accuracy <span className="muted">Resolved forecasts only</span></div>{summary.isLoading ? <div className="panel-state">Loading audit metrics...</div> : summary.isError ? <div className="panel-state panel-error">Audit metrics unavailable</div> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Horizon</th><th className="numeric">Resolved sample</th><th className="numeric">Direction accuracy</th><th className="numeric">Mean absolute error</th></tr></thead><tbody>{HORIZONS.map(h => { const s = summary.data?.accuracy_stats[h]; const available = s && s.total_resolved > 0; return <tr key={h}><td className="mono">{h}</td><td className="numeric">{s?.total_resolved ?? 0}</td><td className="numeric">{available ? `${s.directional_accuracy_pct.toFixed(2)}%` : "No resolved sample"}</td><td className="numeric">{available ? `${s.avg_error_pct.toFixed(2)}%` : "--"}</td></tr>; })}</tbody></table></div>}</section>
    <section className="panel"><div className="panel-header">Logged forecasts and realized closes <span className="muted">Latest 50 symbol/date rows</span></div>
      {pivoted.isLoading ? <div className="panel-state">Loading forecasts...</div> : pivoted.isError ? <div className="panel-state panel-error">Audit unavailable <button className="btn-ghost" onClick={() => pivoted.refetch()}>Retry</button></div> : !pivoted.data?.forecasts.length ? <div className="panel-state">No logged forecasts</div> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Prediction date</th><th>Symbol</th><th className="numeric">Model start</th>{HORIZONS.map(h => <th className="numeric" key={h}>{h} target / actual</th>)}</tr></thead><tbody>{pivoted.data.forecasts.map(row => <tr key={`${row.prediction_date}-${row.symbol}-${row.start_price}`}><td className="mono muted">{row.prediction_date}</td><td className="mono"><Link href={`/stock/${row.symbol}`}>{row.symbol}</Link></td><td className="numeric">{fmt.price(row.start_price)}</td>{HORIZONS.map(h => { const f = row.horizons[h]; return <td key={h} className="numeric" title={f?.target_date ? `Target date: ${f.target_date}` : undefined}>{!f ? "--" : <><div>{fmt.price(f.target)} / {f.pred_dir}</div><div style={{ marginTop: 4, fontSize: 10, color: f.status === "RESOLVED" ? f.correct === 1 ? "var(--up)" : "var(--down)" : "var(--neutral)" }}>{f.status === "RESOLVED" ? `${fmt.price(f.actual)} / error ${f.error_pct === null || f.error_pct === undefined ? "--" : `${f.error_pct.toFixed(2)}%`} / ${f.correct === 1 ? "correct" : "miss"}` : f.status}</div></>}</td>; })}</tr>)}</tbody></table></div>}
    </section>
  </>;
}
