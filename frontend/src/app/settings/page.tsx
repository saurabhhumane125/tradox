"use client";
import { useQuery } from "@tanstack/react-query";
import { api, endpoints } from "@/lib/api";
import PageHeader from "@/components/ui/PageHeader";
import { Settings as SetIcon, Database, BarChart2 } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import RefreshButton from "@/components/ui/RefreshButton";

function Section({ title, icon: Icon, children }: { title: string; icon: LucideIcon; children: ReactNode }) {
  return (
    <div className="panel" style={{ overflow: "hidden", marginBottom: 16 }}>
      <div className="panel-header">
        <Icon size={13} color="var(--muted)" />
        <span>{title}</span>
      </div>
      <div>{children}</div>
    </div>
  );
}

function KV({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="settings-row">
      <span style={{ fontSize: 12, color: "#8A99A8" }}>{label}</span>
      <span className="mono">
        {value == null ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value)}
      </span>
    </div>
  );
}

export default function SettingsPage() {
  const generalQuery = useQuery({ queryKey: ["s-g"], queryFn: async () => (await api.get(endpoints.settings)).data });
  const dataQuery = useQuery({ queryKey: ["s-d"], queryFn: async () => (await api.get("/settings/data")).data });
  const backtestQuery = useQuery({ queryKey: ["s-b"], queryFn: async () => (await api.get("/settings/backtest")).data });
  const general = generalQuery.data, dataCfg = dataQuery.data, backtest = backtestQuery.data;
  const queries = [generalQuery, dataQuery, backtestQuery];

  return (
    <>
      <PageHeader title="Settings" subtitle="Workspace configuration and engine parameters. Read-only."
        actions={<RefreshButton fetching={queries.some(query => query.isFetching)} onRefresh={() => { queries.forEach(query => { void query.refetch(); }); }} />} />
      {queries.some(query => query.isError) && <div className="status-line panel-error">Some configuration is unavailable. Refresh to retry.</div>}

      <div style={{ maxWidth: 900 }}>
        <Section title="General" icon={SetIcon}>
          <KV label="Environment" value={general?.env} />
          <KV label="Paper Capital" value={general?.paper_capital ? `₹${general.paper_capital.toLocaleString("en-IN")}` : "—"} />
          <KV label="Broker" value={general?.broker} />
          <KV label="Mode" value={general?.mode} />
        </Section>

        <Section title="Data Config" icon={Database}>
          <KV label="Swing Years" value={dataCfg?.historical?.swing?.years} />
          <KV label="Intraday Months" value={dataCfg?.historical?.intraday?.months} />
          <KV label="Market Open" value={dataCfg?.market_hours?.open_time} />
          <KV label="Market Close" value={dataCfg?.market_hours?.close_time} />
          <KV label="No Trade First" value={dataCfg?.market_hours?.no_trade_open_minutes ? `${dataCfg.market_hours.no_trade_open_minutes} min` : "—"} />
        </Section>

        <Section title="Backtest Config" icon={BarChart2}>
          <KV label="Initial Capital" value={backtest?.capital?.initial_cash ? `₹${backtest.capital.initial_cash.toLocaleString("en-IN")}` : "—"} />
          <KV label="Slippage" value={backtest?.execution?.slippage_pct ? `${(backtest.execution.slippage_pct * 100).toFixed(3)}%` : "—"} />
          <KV label="Brokerage" value={backtest?.execution?.brokerage_per_order ? `₹${backtest.execution.brokerage_per_order}` : "—"} />
          <KV label="Max Positions" value={backtest?.risk?.max_open_positions} />
          <KV label="Risk Per Trade" value={backtest?.risk?.risk_per_trade_pct ? `${(backtest.risk.risk_per_trade_pct * 100).toFixed(0)}%` : "—"} />
          <KV label="Allow Short" value={backtest?.risk?.allow_short ? "Yes" : "No"} />
        </Section>
      </div>
    </>
  );
}
