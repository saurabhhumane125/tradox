import axios from "axios";

const BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export const api = axios.create({
  baseURL: BASE,
  timeout: 120000,
});

export const endpoints = {
  universe: "/stocks/universe",
  prediction: (symbol: string, tf: string) =>
    `/stocks/${symbol}/prediction?timeframe=${tf}`,
  history: (symbol: string, tf: string, days: number) =>
    `/stocks/${symbol}/history?timeframe=${tf}&days=${days}`,
  indicators: (symbol: string, tf: string) =>
    `/stocks/${symbol}/indicators?timeframe=${tf}`,
  news: (symbol: string, hours: number) =>
    `/stocks/${symbol}/news?hours=${hours}`,
  allPredictions: (tf: string) =>
    `/prediction/all/predict?timeframe=${tf}`,
  screener: (tf: string, signal: string) =>
    `/prediction/screener/signals?timeframe=${tf}&signal=${signal}`,
  newsRecent: (hours: number) => `/news/recent?hours=${hours}`,
  health: "/health",
  session: (symbol: string, tf: string) => `/market/session/${symbol}?timeframe=${tf}`,
  settings: "/settings/",
  swingForecast: (symbol: string) => `/swing/forecast/${symbol}`,

  auditSummary: "/swing/audit/summary",
  auditPivoted: (limit: number = 50) => `/swing/audit/pivoted?limit=${limit}`,
  auditExportCsv: "/swing/audit/export-csv",

paperPortfolio: (p: string) => `/paper/portfolio/${p}`,
paperTrade: (p: string) => `/paper/trade/${p}`,
paperClose: (p: string, s: string) => `/paper/close/${p}/${s}`,
paperHistory: (p: string) => `/paper/history/${p}`,
paperOrders: (p: string) => `/paper/orders/${p}`,
paperPerformance: (p: string) => `/paper/performance/${p}`,
paperExport: (p: string) => `/paper/export/${p}`,

agentStatus: "/agent/status",
agentEnable: "/agent/enable",
agentMode: "/agent/mode",
agentRunOnce: "/agent/run-once",
agentStart: "/agent/loop/start",
agentStop: "/agent/loop/stop",
agentKillOn: "/agent/kill/activate",
agentKillReset: "/agent/kill/reset",
agentDecisions: "/agent/decisions",
agentSuggestions: "/agent/suggestions",
agentSuggestAction: (id: number) => `/agent/suggestions/${id}`,
agentGate: "/agent/gate-check",

assistantHealth: "/assistant/health",
assistantChat: "/assistant/chat",
assistantNewSession: "/assistant/session/new",
assistantSessions: "/assistant/sessions",
assistantMessages: (id: string) => `/assistant/sessions/${id}/messages`,

assistantAlerts: "/assistant/alerts",
assistantAlertsDismiss: (id: number) => `/assistant/alerts/${id}/dismiss`,
assistantAlertsDismissAll: "/assistant/alerts/dismiss-all",
assistantPrefs: "/assistant/prefs",
assistantWatchlistAdd: (sym: string) => `/assistant/prefs/watchlist/add?symbol=${sym}`,
assistantWatchlistRemove: (sym: string) => `/assistant/prefs/watchlist/remove?symbol=${sym}`,
};
