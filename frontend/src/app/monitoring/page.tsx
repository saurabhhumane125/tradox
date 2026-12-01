"use client";

import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import PageHeader from "@/components/ui/PageHeader";
import RefreshButton from "@/components/ui/RefreshButton";

type Health = { ts: string; cpu_pct: number; ram_pct: number; disk_pct: number; gpu_pct: number | null; ws_connected: number };
type Event = { id: number; ts: string; kind: string; symbol?: string; timeframe?: string; severity: string; details_json: string };
type Alert = { id: number; ts: string; level: string; category: string; title: string; message: string };
type Accuracy = { samples?: number; sufficient?: boolean; directional_accuracy?: number };
type Drift = { checked?: boolean; features_drifted?: number; consecutive_hits?: number; drifted?: boolean };
type Retrain = { enabled: boolean; last_intraday: string | null; last_swing: string | null; drift_triggered_tfs: string[] };
const TIMEFRAMES = ["1minute", "5minute", "15minute", "30minute", "day"];
const timeframeLabel = (tf: string) => tf === "day" ? "1D" : tf.replace("minute", "m");
const tone = (level: string) => /critical|error/i.test(level) ? "signal-sell" : /warn/i.test(level) ? "signal-hold" : "tag";
function utcTime(value?: string | null) {
  if (!value) return "Unavailable";
  const timestamp = value.replace(" ", "T");
  return `${value.slice(0, 10)} / ${fmt.time(/Z$|[+-]\d\d:\d\d$/.test(timestamp) ? timestamp : timestamp + "Z")} IST`;
}
function eventDetails(value: string) {
  try { return Object.entries(JSON.parse(value)).map(([key, entry]) => `${key.replaceAll("_", " ")}: ${typeof entry === "object" ? JSON.stringify(entry) : entry}`).join(" / "); }
  catch { return value || "No details"; }
}

export default function MonitoringPage() {
  const health = useQuery<{ snapshots: Health[] }>({ queryKey: ["monitor-health"], queryFn: async () => (await api.get("/monitoring/health/latest?limit=1")).data, refetchInterval: 30000 });
  const quality = useQuery<{ events: Event[] }>({ queryKey: ["monitor-quality"], queryFn: async () => (await api.get("/monitoring/data-quality/events?limit=20")).data, refetchInterval: 30000 });
  const alerts = useQuery<{ alerts: Alert[] }>({ queryKey: ["monitor-alerts"], queryFn: async () => (await api.get("/monitoring/alerts?limit=20")).data, refetchInterval: 30000 });
  const models = useQuery<{ last_accuracy: Record<string, Accuracy>; last_drift: Record<string, Drift> }>({ queryKey: ["monitor-models"], queryFn: async () => (await api.get("/monitoring/model/monitor/state")).data, refetchInterval: 30000 });
  const retrain = useQuery<Retrain>({ queryKey: ["monitor-retrain"], queryFn: async () => (await api.get("/monitoring/retrain/status")).data, refetchInterval: 30000 });
  const refresh = () => { void Promise.all([health.refetch(), quality.refetch(), alerts.refetch(), models.refetch(), retrain.refetch()]); };
  const run = useMutation({ mutationFn: async (timeframes: string[] | null) => (await api.post("/monitoring/retrain/run", timeframes)).data,
    onSuccess: refresh,
  });
  const snapshot = health.data?.snapshots[0];
  const fetching = [health, quality, alerts, models, retrain].some(query => query.isFetching);

  return <>
    <PageHeader title="System monitoring" subtitle="Operational health, data quality and model maintenance in one place."
      actions={<RefreshButton fetching={fetching} onRefresh={refresh} />} />
    {health.isError && <div className="status-line panel-error">System health is unavailable. Refresh to retry.</div>}
    <div className="stats-strip">{([
      ["CPU utilization", snapshot?.cpu_pct], ["Memory utilization", snapshot?.ram_pct],
      ["Disk utilization", snapshot?.disk_pct], ["GPU utilization", snapshot?.gpu_pct],
    ] as const).map(([label, value]) => <div className="stat-cell" key={label}>
      <div className="stat-label">{label}</div><div className="value mono">{typeof value === "number" ? `${value.toFixed(1)}%` : "—"}</div>
      <div className="utilization-track">{typeof value === "number" && <div style={{ width: `${Math.min(100, Math.max(0, value))}%`, background: value >= 90 ? "var(--down)" : value >= 75 ? "var(--neutral)" : "var(--up)" }} />}</div>
    </div>)}</div>
    <div className="status-line muted mono">Snapshot {utcTime(snapshot?.ts)} <span style={{ margin: "0 12px" }}>/</span> Broker WebSocket {snapshot ? snapshot.ws_connected ? "connected" : "disconnected" : "unavailable"}</div>

    <div className="desk-stack">
      <section className="panel"><div className="panel-header">Model monitor <Link href="/audit" className="muted">Open forecast audit ↗</Link></div>
        {models.isError ? <div className="panel-state panel-error">Model monitor unavailable</div> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Timeframe</th><th className="numeric">Reported sample</th><th className="numeric">Reported direction accuracy</th><th>Drift state</th><th className="numeric">Flagged features</th><th className="numeric">Consecutive hits</th></tr></thead><tbody>{TIMEFRAMES.map(tf => {
          const accuracy = models.data?.last_accuracy?.[tf]; const drift = models.data?.last_drift?.[tf];
          return <tr key={tf}><td className="mono">{timeframeLabel(tf)}</td><td className="numeric">{accuracy?.samples ?? "—"}</td>
            <td className="numeric">{accuracy?.sufficient && typeof accuracy.directional_accuracy === "number" ? `${(accuracy.directional_accuracy * 100).toFixed(1)}%` : "Awaiting evaluated outcomes"}</td>
            <td><span className={!drift || drift.checked === false ? "tag" : drift.drifted ? "signal-hold" : "tag"}>{!drift || drift.checked === false ? "NOT AVAILABLE" : drift.drifted ? "DRIFT FLAGGED" : "NO DRIFT FLAG"}</span></td>
            <td className="numeric">{drift?.features_drifted ?? "—"}</td><td className="numeric">{drift?.consecutive_hits ?? "—"}</td></tr>;
        })}</tbody></table></div>}
      </section>

      <section className="panel"><div className="panel-header">Data quality events <span className="muted">Latest 20 recorded events</span></div>
        {quality.isError ? <div className="panel-state panel-error">Data quality events unavailable</div> : !quality.data?.events.length ? <div className="panel-state">{quality.isLoading ? "Loading quality events…" : "No recorded quality events"}</div> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Observed</th><th>Severity</th><th>Event</th><th>Scope</th><th>Details</th></tr></thead><tbody>{quality.data.events.map(event => <tr key={event.id}><td className="mono muted">{utcTime(event.ts)}</td><td><span className={tone(event.severity)}>{event.severity.toUpperCase()}</span></td><td>{event.kind.replaceAll("_", " ")}</td><td className="mono">{[event.symbol, event.timeframe].filter(Boolean).join(" / ") || "System"}</td><td className="monitor-message muted">{eventDetails(event.details_json)}</td></tr>)}</tbody></table></div>}
      </section>

      <section className="panel"><div className="panel-header">Model maintenance <span className="muted">Candidate validation gates apply</span></div>
        <div className="maintenance-body">
          {retrain.isError ? <p className="panel-error">Retraining status unavailable</p> : <div className="maintenance-meta"><span>Scheduler <strong>{retrain.data ? retrain.data.enabled ? "Enabled" : "Disabled" : "Unavailable"}</strong></span><span>Last intraday cycle <strong className="mono">{utcTime(retrain.data?.last_intraday)}</strong></span><span>Last daily cycle <strong className="mono">{utcTime(retrain.data?.last_swing)}</strong></span></div>}
          <div className="toolbar" style={{ marginBottom: 0 }}><button className="btn-primary" disabled={run.isPending} onClick={() => run.mutate(null)}>{run.isPending ? "Training candidates…" : "Retrain all timeframes"}</button>{TIMEFRAMES.map(tf => <button key={tf} disabled={run.isPending} onClick={() => run.mutate([tf])}>Retrain {timeframeLabel(tf)}</button>)}</div>
          {run.isError && <p role="alert" className="panel-error">Retraining request failed. Review the backend status before retrying.</p>}
          {run.isSuccess && <p role="status" className="muted">Training cycle finished. Candidate promotion remains subject to validation.</p>}
        </div>
      </section>

      <section className="panel"><div className="panel-header">Operational alerts <span className="muted">Latest 20 recorded alerts</span></div>
        {alerts.isError ? <div className="panel-state panel-error">Alerts unavailable</div> : !alerts.data?.alerts.length ? <div className="panel-state">{alerts.isLoading ? "Loading alerts…" : "No recorded alerts"}</div> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Observed</th><th>Level</th><th>Category</th><th>Alert</th><th>Details</th></tr></thead><tbody>{alerts.data.alerts.map(alert => <tr key={alert.id}><td className="mono muted">{utcTime(alert.ts)}</td><td><span className={tone(alert.level)}>{alert.level.toUpperCase()}</span></td><td>{alert.category}</td><td>{alert.title}</td><td className="monitor-message muted">{alert.message}</td></tr>)}</tbody></table></div>}
      </section>
    </div>
  </>;
}
