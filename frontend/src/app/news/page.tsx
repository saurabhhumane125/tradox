"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api, endpoints } from "@/lib/api";
import { fmt } from "@/lib/formatters";
import PageHeader from "@/components/ui/PageHeader";
import RefreshButton from "@/components/ui/RefreshButton";
type Article = { id: number; title: string; url?: string; source: string; affected_symbols?: string | string[]; published_at?: string; sentiment_score?: number | null; verified?: boolean; verification_status?: string; impact_level?: string };
function symbols(value: Article["affected_symbols"]): string[] { try { const parsed = typeof value === "string" ? JSON.parse(value) : value; return Array.isArray(parsed) ? parsed.filter((s): s is string => typeof s === "string") : []; } catch { return []; } }
export default function NewsPage() {
  const [hours, setHours] = useState(24);
  const query = useQuery<{ count: number; items: Article[] }>({ queryKey: ["news", hours], queryFn: async () => (await api.get(endpoints.newsRecent(hours))).data, refetchInterval: 60000 });
  return <>
    <PageHeader title="News wire" subtitle="The context behind the move. Sources, verification and sentiment at a glance." actions={<RefreshButton fetching={query.isFetching} onRefresh={() => { void query.refetch(); }} />} />
    <div className="toolbar">{[6, 12, 24, 48].map(h => <button key={h} aria-pressed={hours === h} onClick={() => setHours(h)}>{h}h</button>)}<span className="muted" style={{ marginLeft: "auto" }}>{query.data?.items.length ?? 0} shown / {query.data?.count ?? 0} matching</span></div>
    <section className="panel"><div className="panel-header">Market headlines <span className="muted">Refresh 60s</span></div>
      {query.isLoading ? <div className="panel-state">Loading articles...</div> : query.isError ? <div className="panel-state panel-error">News unavailable. Retry with Refresh.</div> : !query.data?.items.length ? <div className="panel-state">No articles in this window</div> : <div className="table-scroll"><table className="data-table" style={{ whiteSpace: "normal", minWidth: 650 }}><thead><tr><th>Published</th><th>Headline / symbols</th><th>Source / verification</th><th className="numeric">Sentiment</th><th>Impact</th></tr></thead><tbody>{query.data.items.map(item => {
        const score = item.sentiment_score;
        const available = typeof score === "number" && Number.isFinite(score);
        return <tr key={item.id}><td className="mono muted" style={{ whiteSpace: "nowrap", verticalAlign: "top" }}>{item.published_at ? <time dateTime={item.published_at} title={item.published_at}>{item.published_at.slice(0, 10)}<br />{fmt.time(item.published_at)} IST</time> : "--"}</td><td style={{ minWidth: 260, lineHeight: 1.6 }}><a href={item.url && /^https?:\/\//i.test(item.url) ? item.url : undefined} target="_blank" rel="noreferrer">{item.title}</a><div style={{ display: "flex", gap: 5, marginTop: 5, flexWrap: "wrap" }}>{symbols(item.affected_symbols).slice(0, 5).map(symbol => symbol === "MARKET" ? <span className="tag" key={symbol}>MARKET</span> : <Link className="tag" key={symbol} href={`/stock/${encodeURIComponent(symbol)}`}>{symbol}</Link>)}</div></td><td className="muted" style={{ verticalAlign: "top" }}>{item.source}<br /><span style={{ fontSize: 10, color: item.verified ? "var(--up)" : "var(--muted)" }}>{item.verified ? "Verified" : item.verification_status ?? "Unverified"}</span></td><td className="numeric" style={{ color: !available ? "var(--muted)" : score > .1 ? "var(--up)" : score < -.1 ? "var(--down)" : "var(--neutral)", verticalAlign: "top" }}>{fmt.sentiment(score)}<br />{available ? `${score >= 0 ? "+" : ""}${score.toFixed(3)}` : "--"}</td><td className="muted" style={{ verticalAlign: "top" }}>{item.impact_level ?? "--"}</td></tr>;
      })}</tbody></table></div>}
    </section>
  </>;
}
