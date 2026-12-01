"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutDashboard, TrendingUp, Search, Briefcase, Newspaper, BarChart2, Settings, Activity, Target } from "lucide-react";
const navigation = [
  { href: "/", icon: LayoutDashboard, label: "Overview", group: "Workspace" },
  { href: "/stock/RELIANCE", icon: TrendingUp, label: "Stocks" },
  { href: "/screener", icon: Search, label: "Screener" },
  { href: "/paper-trading", icon: Briefcase, label: "Manual paper" },
  { href: "/news", icon: Newspaper, label: "News", group: "Research" },
  { href: "/backtest", icon: BarChart2, label: "Backtest" },
  { href: "/audit", icon: Target, label: "Forecast audit" },
  { href: "/monitoring", icon: Activity, label: "Monitoring", group: "System" },
  { href: "/settings", icon: Settings, label: "Settings" },
];
export default function Sidebar() {
  const path = usePathname();
  return <aside className="terminal-sidebar" aria-label="Main navigation">
    <Link href="/" className="terminal-brand" aria-label="Tradox overview"><span className="terminal-brand-mark mono">T<span>X</span></span><span className="terminal-brand-name">TRADO<span>X</span></span></Link>
    <nav style={{ flex: 1, overflowY: "auto" }}>{navigation.map(({ href, icon: Icon, label, group }) => {
      const active = href === "/" ? path === "/" : path.startsWith(href.startsWith("/stock/") ? "/stock/" : href);
      return <div key={href}>{group && <div className="nav-label">{group}</div>}<Link href={href} title={label} className="terminal-nav" aria-current={active ? "page" : undefined}><Icon size={15} aria-hidden="true" /><span>{label}</span></Link></div>;
    })}</nav>
    <div className="sidebar-footer"><div className="sidebar-mode"><span className="status-dot" />MANUAL PAPER</div><div className="muted">Clarity before every trade.</div></div>
  </aside>;
}
