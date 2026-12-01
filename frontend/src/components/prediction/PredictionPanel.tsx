"use client";
import { fmt } from "@/lib/formatters";
import type { Prediction } from "@/types/prediction";
function Row({ label, value, color }: { label: string; value: string; color?: string }) { return <div style={{ display: "flex", justifyContent: "space-between", gap: 12, padding: "6px 0" }}><span className="muted" style={{ fontSize: 11 }}>{label}</span><span className="mono" style={{ textAlign: "right", color, overflowWrap: "anywhere" }}>{value}</span></div>; }
export default function PredictionPanel({ prediction: p }: { prediction: Prediction }) {
  const color = p.signal === "BUY" ? "var(--up)" : p.signal === "SELL" ? "var(--down)" : "var(--neutral)";
  const direction = p.direction;
  return <section className="panel">
    <div className="panel-header">Decision support <span className="muted">{p.predicted_at ? `${fmt.time(p.predicted_at)} IST` : "No timestamp"}</span></div>
    <div style={{ padding: 12 }}><div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", marginBottom: 12 }}><span className="mono" style={{ color, fontSize: 24, fontWeight: 600 }}>{p.signal}</span><span className="muted">{typeof p.confidence === "number" ? `${p.confidence.toFixed(1)}/100 model score` : "Score unavailable"}</span></div>
      <div className="stat-label" style={{ marginBottom: 6 }}>Raw direction probabilities · Uncalibrated</div>
      {([['Up', direction?.up, 'var(--up)'], ['Sideways', direction?.sideways, 'var(--neutral)'], ['Down', direction?.down, 'var(--down)']] as const).map(([label, value, tone]) => <div key={label} style={{ marginBottom: 8 }}><Row label={label} value={typeof value === "number" ? `${value.toFixed(1)}%` : "--"} color={tone} /><div style={{ height: 2, background: "var(--line)" }}><div style={{ width: `${Math.min(100, Math.max(0, value ?? 0))}%`, height: "100%", background: tone }} /></div></div>)}
      <div className="panel-header" style={{ padding: "10px 0", marginTop: 12 }}>Model price levels</div>
      <Row label="Model basis" value={fmt.price(p.model_price ?? p.current_price)} />
      <Row label="Entry zone" value={p.entry_zone?.length ? p.entry_zone.map(v => fmt.price(v)).join(" - ") : "--"} />
      <Row label="Forecast target" value={fmt.price(p.target_price)} />
      <Row label="Target 1" value={fmt.price(p.target1)} color="var(--up)" />
      <Row label="Target 2" value={fmt.price(p.target2)} color="var(--up)" />
      <Row label="Bullish / bearish" value={`${fmt.price(p.target_bullish)} / ${fmt.price(p.target_bearish)}`} />
      <div className="panel-header" style={{ padding: "10px 0", marginTop: 12 }}>Risk and sizing</div>
      <Row label="Stop loss" value={fmt.price(p.stop_loss)} color="var(--down)" />
      <Row label="Risk : reward" value={typeof p.risk_reward === "number" ? `${p.risk_reward.toFixed(2)}x` : "--"} />
      <Row label="Risk level" value={p.risk_level ?? "--"} />
      <Row label="Position estimate" value={fmt.inr(p.position_size_inr)} />
      <Row label="Quantity estimate" value={p.quantity === undefined ? "--" : `${p.quantity} shares`} />
      <div className="panel-header" style={{ padding: "10px 0", marginTop: 12 }}>Model context</div>
      <Row label="Feature as of" value={p.feature_as_of ?? "Unknown"} />
      <Row label="Model version" value={p.model_version ?? "Unknown"} />
      <Row label="Cross-model agreement" value="Not measured" />
      <Row label="Regime" value={p.regime ?? "--"} />
      <Row label="Expected return" value={fmt.pct(p.predicted_return_pct)} />
      <Row label="News sentiment" value={fmt.sentiment(p.news_sentiment)} />
      <Row label="Entry window" value={p.entry_window ?? "--"} />
      <p className="muted" style={{ margin: "12px 0 0", fontSize: 10, lineHeight: 1.6 }}>Levels use the model basis. Quotes may differ. The model score is heuristic, not a measured win probability. Live trading edge remains unverified.</p>
    </div>
  </section>;
}
