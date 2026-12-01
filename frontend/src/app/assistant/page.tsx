"use client";
import { useEffect, useState } from "react";
import { api, endpoints } from "@/lib/api";
import PageHeader from "@/components/ui/PageHeader";
import { Bell, Bot, MessageSquare, Radio, Settings as SettingsIcon } from "lucide-react";

export default function AssistantFullPage() {
  const [alerts, setAlerts] = useState<any[]>([]);
  const [prefs, setPrefs] = useState<any>(null);
  const [sessions, setSessions] = useState<any[]>([]);

  async function refresh() {
    try {
      const [a, p, s] = await Promise.all([
        api.get(endpoints.assistantAlerts + "?limit=100&only_undismissed=false"),
        api.get(endpoints.assistantPrefs),
        api.get("/assistant/sessions"),
      ]);
      setAlerts(a.data.alerts || []);
      setPrefs(p.data);
      setSessions(s.data.sessions || []);
    } catch {}
  }

  useEffect(() => { refresh(); const id = setInterval(refresh, 15000); return () => clearInterval(id); }, []);

  async function updatePrefs(patch: any) {
    const { data } = await api.post(endpoints.assistantPrefs, patch);
    setPrefs(data);
  }

  const card: React.CSSProperties = {
    background: "#0E131A", border: "1px solid #161C24", borderRadius: 0,
    padding: 16, marginBottom: 12,
  };

  return (
    <>
      <PageHeader title="AI Copilot" subtitle="Assistant history, alerts and preferences" />
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) 340px", gap: 20 }}>
        <div>
          <div style={card}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <Bell size={14} color="#FFC107" />
              <span style={{ fontSize: 13, fontWeight: 600, color: "#E0E6ED" }}>Alerts ({alerts.length})</span>
              <button onClick={() => api.post(endpoints.assistantAlertsDismissAll).then(refresh)}
                style={{ marginLeft: "auto", background: "transparent", border: "1px solid #161C24",
                         color: "#8A99A8", borderRadius: 0, padding: "4px 10px", fontSize: 11, cursor: "pointer" }}>
                Dismiss all
              </button>
            </div>
            <div style={{ maxHeight: 320, overflowY: "auto" }}>
              {alerts.length === 0 && <div style={{ color: "#8A99A8", fontSize: 12, padding: 20, textAlign: "center" }}>No alerts</div>}
              {alerts.map(a => (
                <div key={a.id} style={{ display: "flex", padding: 10, borderBottom: "1px solid #161C24" }}>
                  <div style={{ flex: 1 }}>
                    <div style={{ color: "#E0E6ED", fontSize: 12, fontWeight: 600 }}>{a.title}</div>
                    <div style={{ color: "#8A99A8", fontSize: 11 }}>{a.message}</div>
                    <div style={{ color: "#8A99A8", fontSize: 10, marginTop: 2 }}>{a.created_at} · {a.severity}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div style={card}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <MessageSquare size={14} color="#FFC107" />
              <span style={{ fontSize: 13, fontWeight: 600, color: "#E0E6ED" }}>Recent Sessions</span>
            </div>
            {sessions.length === 0 && <div style={{ color: "#8A99A8", fontSize: 12 }}>No sessions yet</div>}
            {sessions.slice(0, 20).map(s => (
              <div key={s.session_id} style={{ padding: 8, borderBottom: "1px solid #161C24" }}>
                <div style={{ color: "#E0E6ED", fontSize: 12 }}>{s.title || "Chat"}</div>
                <div style={{ color: "#8A99A8", fontSize: 10 }}>{s.updated_at}</div>
              </div>
            ))}
          </div>
        </div>

        <div>
          <div style={card}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <SettingsIcon size={14} color="#00E676" />
              <span style={{ fontSize: 13, fontWeight: 600, color: "#E0E6ED" }}>Preferences</span>
            </div>
            {prefs && (
              <>
                <div style={{ marginBottom: 12 }}>
                  <div style={{ color: "#8A99A8", fontSize: 11, marginBottom: 4 }}>Risk profile</div>
                  <select value={prefs.risk_profile}
                    onChange={e => updatePrefs({ risk_profile: e.target.value })}
                    style={{ width: "100%", background: "#151A24", color: "#E0E6ED",
                             border: "1px solid #161C24", borderRadius: 0, padding: 6, fontSize: 12 }}>
                    <option value="conservative">Conservative</option>
                    <option value="moderate">Moderate</option>
                    <option value="aggressive">Aggressive</option>
                  </select>
                </div>
                <div style={{ marginBottom: 12 }}>
                  <div style={{ color: "#8A99A8", fontSize: 11, marginBottom: 4 }}>Watchlist</div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginBottom: 6 }}>
                    {(prefs.watchlist || []).map((s: string) => (
                      <span key={s} style={{ background: "#FFC10720", color: "#FFC107",
                                             padding: "3px 8px", borderRadius: 0, fontSize: 11 }}>
                        {s}
                        <button onClick={() => api.post(endpoints.assistantWatchlistRemove(s)).then(refresh)}
                          style={{ marginLeft: 4, background: "transparent", border: "none",
                                   color: "#FFC107", cursor: "pointer" }}>×</button>
                      </span>
                    ))}
                  </div>
                  <input placeholder="Add symbol + Enter"
                    onKeyDown={(e: any) => {
                      if (e.key === "Enter" && e.target.value.trim()) {
                        api.post(endpoints.assistantWatchlistAdd(e.target.value.trim().toUpperCase())).then(refresh);
                        e.target.value = "";
                      }
                    }}
                    style={{ width: "100%", background: "#151A24", color: "#E0E6ED",
                             border: "1px solid #161C24", borderRadius: 0, padding: 6, fontSize: 12 }} />
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </>
  );
}