"use client";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { Search, X } from "lucide-react";
import { api, endpoints } from "@/lib/api";
import { useTradingStore } from "@/store/tradingStore";
import type { Stock } from "@/types/stock";

export default function TopBar() {
  const router = useRouter();
  const path = usePathname();
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [now, setNow] = useState(0);
  const { streamState, frameSymbolCount, lastFrameAt } = useTradingStore();
  const { data, isLoading, isError, refetch } = useQuery<{ stocks: Stock[] }>({ queryKey: ["universe"], queryFn: async () => (await api.get(endpoints.universe)).data, staleTime: 60000 });
  const health = useQuery<{ authenticated: boolean; mode: string }>({ queryKey: ["health"], queryFn: async () => (await api.get(endpoints.health)).data, refetchInterval: 10000 });
  const results = (data?.stocks ?? []).filter(s => `${s.symbol} ${s.name}`.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 30);
  const selected = Math.min(active, Math.max(0, results.length - 1));
  useEffect(() => {
    const key = (event: KeyboardEvent) => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k" && !document.querySelector(".launch-intro")) { event.preventDefault(); setOpen(value => !value); } };
    document.addEventListener("keydown", key);
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => { document.removeEventListener("keydown", key); clearInterval(timer); };
  }, []);
  useEffect(() => {
    if (open) { dialog.current?.showModal(); input.current?.focus(); }
    else if (dialog.current?.open) dialog.current.close();
  }, [open]);
  useEffect(() => { document.getElementById(`symbol-option-${selected}`)?.scrollIntoView({ block: "nearest" }); }, [selected]);
  const choose = (symbol: string) => { setOpen(false); setQuery(""); setActive(0); router.push(`/stock/${encodeURIComponent(symbol)}`); };
  const streamText = streamState !== "connected" ? streamState.toUpperCase() : !lastFrameAt || now - lastFrameAt > 15000 ? "AWAITING FEED" : frameSymbolCount ? `STREAM ${frameSymbolCount}` : "NO TICKS";
  const workspace = path.startsWith("/stock/") ? decodeURIComponent(path.split("/").pop() || "Stocks") : ({ "/": "Overview", "/screener": "Screener", "/paper-trading": "Paper desk", "/news": "News wire", "/backtest": "Backtest", "/audit": "Forecast audit", "/monitoring": "Monitoring", "/settings": "Settings" } as Record<string, string>)[path] || "Workspace";
  const clock = now ? new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(now) : "--:--:--";
  return <>
    <header className="terminal-topbar">
      <div className="workspace-location"><span className="muted">Workspace</span><span className="workspace-separator">/</span><span>{workspace}</span></div>
      <button className="symbol-search" onClick={() => setOpen(true)} aria-haspopup="dialog"><Search size={14} /><span>Find a company or symbol</span><kbd>⌘ / Ctrl K</kbd></button>
      <div className="topbar-status mono">
        <span className="connection-status" title="Broker authentication; separate from price delivery" style={{ color: health.isError ? "var(--down)" : health.data?.authenticated ? "var(--up)" : "var(--neutral)" }}><span className="status-dot" />{health.isError ? "API OFFLINE" : health.data ? health.data.authenticated ? "BROKER AUTH" : "NO AUTH" : "API CHECK"}</span>
        <span className="connection-status feed-status" style={{ color: streamText.startsWith("STREAM") ? "var(--up)" : "var(--neutral)" }}><span className="status-dot" />{streamText}</span>
        <span className="topbar-detail terminal-clock">{clock}<span className="muted"> IST</span></span>
      </div>
    </header>
    <dialog ref={dialog} className="command-dialog" aria-label="Search NSE stock universe" onCancel={() => setOpen(false)} onClose={() => setOpen(false)} onClick={event => { if (event.target === dialog.current) { const box = dialog.current.getBoundingClientRect(); if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) setOpen(false); } }}>
      <div className="panel-header">Symbol directory <span className="muted">{data?.stocks.length ?? 0} stocks</span><button className="btn-ghost" onClick={() => setOpen(false)} aria-label="Close search"><X size={12} /></button></div>
      <input ref={input} className="command-input mono" role="combobox" aria-label="Search symbol or company" aria-expanded={open} aria-controls="symbol-results" aria-activedescendant={results.length ? `symbol-option-${selected}` : undefined} aria-autocomplete="list" placeholder="Symbol or company name..." value={query} onChange={event => { setQuery(event.target.value); setActive(0); }} onKeyDown={event => {
        if (event.key === "ArrowDown") { event.preventDefault(); setActive(Math.min(selected + 1, results.length - 1)); }
        if (event.key === "ArrowUp") { event.preventDefault(); setActive(Math.max(0, selected - 1)); }
        if (event.key === "Enter" && results[selected]) { event.preventDefault(); choose(results[selected].symbol); }
      }} />
      <div id="symbol-results" role="listbox" aria-label="Matching stocks" style={{ maxHeight: "45vh", overflowY: "auto" }}>
        {isLoading ? <div className="panel-state">Loading universe...</div> : isError ? <div className="panel-state panel-error">Universe unavailable. <button className="btn-ghost" onClick={() => refetch()}>Retry</button></div> : !results.length ? <div className="panel-state">No matching stocks</div> : results.map((stock, index) => <button key={stock.symbol} id={`symbol-option-${index}`} role="option" aria-selected={index === selected} tabIndex={-1} className="command-option" onMouseEnter={() => setActive(index)} onClick={() => choose(stock.symbol)}><span className="mono" style={{ minWidth: 110 }}>{stock.symbol}</span><span className="name">{stock.name}</span><span className="tag">{stock.sector}</span></button>)}
      </div>
      <div className="panel-header muted" style={{ fontWeight: 400 }}>Arrow keys to navigate | Enter to open | Esc to close</div>
    </dialog>
  </>;
}
