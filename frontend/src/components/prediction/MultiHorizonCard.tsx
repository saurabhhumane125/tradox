"use client";
import { useQuery } from "@tanstack/react-query";
import { api, endpoints } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import type { SwingForecastResponse } from "@/types/prediction";
export default function MultiHorizonCard({ symbol }: { symbol: string }) {
  const query = useQuery<SwingForecastResponse>({ queryKey: ["swing-forecast", symbol], queryFn: async () => (await api.get(endpoints.swingForecast(symbol), { params: { log_audit: false } })).data, staleTime: 60000 });
  const forecasts = Object.values(query.data?.forecasts ?? {}).sort((a, b) => a.horizon_days - b.horizon_days);
  return <section className="panel"><div className="panel-header">Swing forecasts <span className="muted">Model basis {fmt.price(query.data?.current_price)}</span></div>
    {query.isLoading ? <div className="panel-state">Computing forecasts...</div> : query.isError ? <div className="panel-state panel-error">Forecast unavailable <button className="btn-ghost" onClick={() => query.refetch()}>Retry</button></div> : !forecasts.length ? <div className="panel-state">No forecasts available</div> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Horizon</th><th>Direction</th><th className="numeric">Target</th><th className="numeric">Return est.</th><th className="numeric">Model score</th></tr></thead><tbody>{forecasts.map(f => <tr key={f.horizon_days}><td className="mono">T+{f.horizon_days}</td><td><span className={f.direction === "UP" ? "signal-buy" : f.direction === "DOWN" ? "signal-sell" : "signal-hold"}>{f.direction}</span></td><td className="numeric">{fmt.price(f.target_price)}</td><td className="numeric">{fmt.pct(f.expected_return_pct)}</td><td className="numeric">{f.confidence_pct.toFixed(1)} / 100</td></tr>)}</tbody></table></div>}
    <div className="muted" style={{ padding: "8px 12px", fontSize: 10 }}>
      <div className="signal-hold">Research forecast · Live trading edge unverified</div>
      <div>Feature basis: {query.data?.quality?.feature_as_of || "Unknown"} | Horizons: calendar days | Confidence: heuristic score, not win probability.</div>
      <div>Contributors: {query.data?.models_fused?.join(" / ") || "Unavailable"}</div>
      {query.data?.quality?.reasons.filter(r => !["HORIZONS_HEURISTIC", "CONFIDENCE_UNCALIBRATED", "PROSPECTIVE_EDGE_UNVERIFIED"].includes(r)).map(r => <div key={r} className="signal-hold">{r.replaceAll("_", " ")}</div>)}
    </div>
  </section>;
}
