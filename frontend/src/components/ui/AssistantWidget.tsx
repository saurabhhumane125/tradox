"use client";
import { useEffect, useRef, useState } from "react";

import { api, endpoints } from "@/lib/api";
import {
  MessageSquare, X, Send, Loader2, Mic, MicOff, Volume2,
  Image as ImageIcon, FileText, Check, XCircle, Radio, Bell,
} from "lucide-react";
import { useWakeWord } from "@/hooks/useWakeWord";

type Msg = { role: "user" | "assistant"; content: string; tools?: any[] };

export default function AssistantWidget() {
  const [open, setOpen] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const [recording, setRecording] = useState(false);
  const [voiceOn, setVoiceOn] = useState(false);
  const mediaRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const [pendingConfs, setPendingConfs] = useState<any[]>([]);
  const fileImgRef = useRef<HTMLInputElement>(null);
  const filePdfRef = useRef<HTMLInputElement>(null);
  const [wakeEnabled, setWakeEnabled] = useState(true);
  const [alerts, setAlerts] = useState<any[]>([]);

  const { active: wakeActive } = useWakeWord(wakeEnabled, () => {
    setOpen(true);
    setTimeout(() => startRecording(true), 300);
  });

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, busy]);

  useEffect(() => {
    const load = async () => {
      try {
        const { data } = await api.get(endpoints.assistantAlerts);
        setAlerts(data.alerts || []);
      } catch {}
    };
    load();
    const id = setInterval(load, 15000);
    return () => clearInterval(id);
  }, []);

  async function ensureSession(): Promise<string> {
    if (sessionId) return sessionId;
    const { data } = await api.post(endpoints.assistantNewSession);
    setSessionId(data.session_id);
    return data.session_id;
  }

  async function sendText(overrideText?: string) {
    const text = (overrideText ?? input).trim();
    if (!text || busy) return;
    setInput("");
    setMessages(m => [...m, { role: "user", content: text }]);
    setBusy(true);
    try {
      const sid = await ensureSession();
      const { data } = await api.post(endpoints.assistantChat, { session_id: sid, message: text });
      const reply = data.reply || "(no reply)";
      setMessages(m => [...m, { role: "assistant", content: reply, tools: data.tool_calls }]);
      setPendingConfs(data.pending_confirmations || []);
      speak(reply);
    } catch (e: any) {
      setMessages(m => [...m, { role: "assistant", content: `Error: ${e?.message ?? "unknown"}` }]);
    } finally {
      setBusy(false);
    }
  }

    async function startRecording(vadMode = false) {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
      });
      const rec = new MediaRecorder(stream, { mimeType: "audio/webm" });
      mediaRef.current = rec;
      chunksRef.current = [];
      rec.ondataavailable = e => e.data.size > 0 && chunksRef.current.push(e.data);
      rec.onstop = async () => {
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        stream.getTracks().forEach(t => t.stop());
        // Skip if very short (<0.5s = accidental)
        if (blob.size < 8000) {
          setBusy(false);
          return;
        }
        const fd = new FormData();
        fd.append("audio", blob, "voice.webm");
        setBusy(true);
        try {
          const { data } = await api.post("/assistant/voice/transcribe", fd);
          const clean = (data.text || "").trim();
          // Reject if empty / just hallucinated stock names alone
          if (!clean || clean.length < 4) return;
          const junkPatterns = /^(reliance|tcs|hdfc|nifty|banks?|buy|sell|portfolio)(\s+(reliance|tcs|hdfc|nifty|banks?|buy|sell|portfolio))*\s*\.?\s*$/i;
          if (junkPatterns.test(clean)) {
            setMessages(m => [...m, { role: "assistant", content: "(no clear speech detected, ignored)" }]);
            return;
          }
          setInput(clean);
          setTimeout(() => sendText(clean), 100);
        } finally {
          setBusy(false);
        }
      };

      // VAD mode: monitor volume, stop after 2s silence (max 15s total)
      if (vadMode) {
        const ctx = new AudioContext();
        const src = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 512;
        src.connect(analyser);
        const buf = new Uint8Array(analyser.frequencyBinCount);
        let lastVoiceTs = Date.now();
        let started = Date.now();
        const SILENCE_MS = 4000;
        const MAX_MS = 30000;
        const VOICE_THRESHOLD = 20;
        const monitor = setInterval(() => {
          analyser.getByteFrequencyData(buf);
          const avg = buf.reduce((a, b) => a + b, 0) / buf.length;
          if (avg > VOICE_THRESHOLD) lastVoiceTs = Date.now();
          const silenceFor = Date.now() - lastVoiceTs;
          const totalFor = Date.now() - started;
          if ((silenceFor > SILENCE_MS && totalFor > 1500) || totalFor > MAX_MS) {
            clearInterval(monitor);
            try { ctx.close(); } catch {}
            if (rec.state === "recording") rec.stop();
            setRecording(false);
          }
        }, 100);
      }

      rec.start();
      setRecording(true);
    } catch (e) {
      console.error("mic error", e);
    }
  }

  function stopRecording() {
    if (mediaRef.current?.state === "recording") {
      mediaRef.current.stop();
    }
    setRecording(false);
  }

  async function speak(text: string) {
    if (!voiceOn || !text) return;
    try {
      const r = await api.post(`/assistant/voice/speak?text=${encodeURIComponent(text.slice(0, 500))}`,
        {}, { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      new Audio(url).play();
    } catch (e) { console.error("tts", e); }
  }

  async function uploadImage(file: File) {
    setBusy(true);
    setMessages(m => [...m, { role: "user", content: `📷 ${file.name}` }]);
    try {
      const fd = new FormData();
      fd.append("image", file);
      const { data } = await api.post("/assistant/image/analyze", fd);
      setMessages(m => [...m, { role: "assistant", content: data.analysis || data.error || "(no result)" }]);
    } catch (e: any) {
      setMessages(m => [...m, { role: "assistant", content: `Error: ${e?.message}` }]);
    } finally { setBusy(false); }
  }

  async function uploadPdf(file: File) {
    setBusy(true);
    setMessages(m => [...m, { role: "user", content: `📄 ${file.name}` }]);
    try {
      const fd = new FormData();
      fd.append("pdf", file);
      const { data } = await api.post("/assistant/pdf/analyze", fd);
      setMessages(m => [...m, { role: "assistant", content: data.summary || data.error || "(no result)" }]);
    } catch (e: any) {
      setMessages(m => [...m, { role: "assistant", content: `Error: ${e?.message}` }]);
    } finally { setBusy(false); }
  }

  async function approveConf(cid: string) {
    try {
      const { data } = await api.post(`/assistant/confirmations/${cid}/approve`);
      setMessages(m => [...m, { role: "assistant", content: `✓ Executed: ${JSON.stringify(data.result || data).slice(0, 200)}` }]);
      setPendingConfs(p => p.filter(c => c.id !== cid));
    } catch (e: any) {
      setMessages(m => [...m, { role: "assistant", content: `Error: ${e?.message}` }]);
    }
  }

  async function rejectConf(cid: string) {
    try {
      await api.post(`/assistant/confirmations/${cid}/reject`);
      setMessages(m => [...m, { role: "assistant", content: `✗ Rejected action` }]);
      setPendingConfs(p => p.filter(c => c.id !== cid));
    } catch (e: any) {
      setMessages(m => [...m, { role: "assistant", content: `Error: ${e?.message}` }]);
    }
  }

  async function dismissAlert(id: number) {
    try {
      await api.post(endpoints.assistantAlertsDismiss(id));
      setAlerts(a => a.filter(x => x.id !== id));
    } catch {}
  }

  return (
    <>
      {!open && (
        <button
          onClick={() => setOpen(true)}
          style={{
            position: "fixed", right: 20, bottom: 20, zIndex: 100,
            width: 52, height: 52, borderRadius: 0,
            background: "#161C24",
            border: "none", color: "white", cursor: "pointer",
            boxShadow: "0 8px 24px rgba(108,99,255,0.35)",
            display: "flex", alignItems: "center", justifyContent: "center",
          }}
        >
          <MessageSquare size={22} />
          {alerts.length > 0 && (
            <span style={{
              position: "absolute", top: -4, right: -4, minWidth: 18, height: 18,
              borderRadius: 0, background: "#FF1744", color: "white",
              fontSize: 10, fontWeight: 700, display: "flex", alignItems: "center", justifyContent: "center",
              padding: "0 5px",
            }}>{alerts.length}</span>
          )}
        </button>
      )}

      <>
        {open && (
          <div
            style={{
              position: "fixed", right: 20, bottom: 20, zIndex: 100,
              width: 380, height: 560, borderRadius: 0,
              background: "#0E131A", border: "1px solid #161C24",
              display: "flex", flexDirection: "column",
              boxShadow: "0 20px 60px rgba(0,0,0,0.5)",
            }}
          >
            <div style={{
              padding: "12px 14px", borderBottom: "1px solid #161C24",
              display: "flex", alignItems: "center", gap: 10,
            }}>
              <div style={{
                width: 28, height: 28, borderRadius: 0,
                background: "#161C24",
                display: "flex", alignItems: "center", justifyContent: "center",
              }}>
                <MessageSquare size={14} color="white" />
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ color: "#E0E6ED", fontSize: 13, fontWeight: 600 }}>Tradox Copilot</div>
                <div style={{ color: "#8A99A8", fontSize: 10 }}>
                  Local AI · {wakeEnabled ? (wakeActive ? "Listening..." : "Wake ON") : "Read-only"}
                </div>
              </div>
              <button onClick={() => setOpen(false)}
                style={{ background: "transparent", border: "none", color: "#8A99A8", cursor: "pointer" }}>
                <X size={18} />
              </button>
            </div>

            {alerts.length > 0 && (
              <div style={{
                background: "#FFC10710", borderBottom: "1px solid #FFC10730",
                padding: 8, maxHeight: 120, overflowY: "auto",
              }}>
                {alerts.slice(0, 3).map((a) => (
                  <div key={a.id} style={{
                    display: "flex", alignItems: "flex-start", gap: 6, marginBottom: 4,
                    fontSize: 11, color: "#E0E6ED",
                  }}>
                    <Bell size={10} color={a.severity === "critical" ? "#FF1744" : a.severity === "warning" ? "#FFC107" : "#FFC107"} style={{ marginTop: 2 }} />
                    <div style={{ flex: 1 }}>
                      <div style={{ fontWeight: 600 }}>{a.title}</div>
                      <div style={{ color: "#8A99A8", fontSize: 10 }}>{a.message?.slice(0, 80)}</div>
                    </div>
                    <button onClick={() => dismissAlert(a.id)}
                      style={{ background: "transparent", border: "none", color: "#8A99A8", cursor: "pointer" }}>
                      <X size={10} />
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div ref={scrollRef} style={{ flex: 1, overflowY: "auto", padding: 12, display: "flex", flexDirection: "column", gap: 8 }}>
              {messages.length === 0 && (
                <div style={{ color: "#8A99A8", fontSize: 12, textAlign: "center", marginTop: 40 }}>
                  Ask about stocks, portfolio, news, FII/DII, sectors, events, agent status…
                  <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 4 }}>
                    {["What's Reliance doing today?", "Show my portfolio", "Top BUY signals", "FII activity"].map(q => (
                      <button key={q} onClick={() => setInput(q)}
                        style={{ background: "#151A24", border: "1px solid #161C24", color: "#8A99A8",
                                 borderRadius: 0, padding: "6px 10px", fontSize: 11, cursor: "pointer" }}>
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {messages.map((m, i) => (
                <div key={i} style={{
                  alignSelf: m.role === "user" ? "flex-end" : "flex-start",
                  maxWidth: "85%",
                  background: m.role === "user" ? "#FFC10720" : "#151A24",
                  border: `1px solid ${m.role === "user" ? "#FFC10740" : "#161C24"}`,
                  borderRadius: 0, padding: "8px 12px",
                  color: "#E0E6ED", fontSize: 12, lineHeight: 1.5,
                  whiteSpace: "pre-wrap", wordBreak: "break-word",
                }}>
                  {m.content}
                  {m.tools && m.tools.length > 0 && (
                    <div style={{ marginTop: 6, fontSize: 10, color: "#8A99A8" }}>
                      🔧 used {m.tools.length} tool(s): {m.tools.map((t: any) => t.name).join(", ")}
                    </div>
                  )}
                </div>
              ))}
              {busy && (
                <div style={{ alignSelf: "flex-start", color: "#8A99A8", fontSize: 11, display: "flex", alignItems: "center", gap: 6 }}>
                  <Loader2 size={12} className="animate-spin" /> thinking...
                </div>
              )}
            </div>

            {pendingConfs.length > 0 && (
              <div style={{
                borderTop: "1px solid #FF174430", padding: 10,
                background: "#FF174410", display: "flex", flexDirection: "column", gap: 6,
              }}>
                <div style={{ fontSize: 10, color: "#FF1744", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.08em" }}>
                  Pending Confirmation
                </div>
                {pendingConfs.map((c) => (
                  <div key={c.id} style={{ display: "flex", flexDirection: "column", gap: 6,
                                           background: "#151A24", border: "1px solid #161C24",
                                           borderRadius: 0, padding: 8 }}>
                    <div style={{ fontSize: 11, color: "#E0E6ED" }}>{c.summary}</div>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button onClick={() => approveConf(c.id)}
                        style={{ flex: 1, background: "#00E676", color: "#0E131A", border: "none",
                                 borderRadius: 0, padding: "6px 10px", fontSize: 11, fontWeight: 600, cursor: "pointer",
                                 display: "flex", alignItems: "center", justifyContent: "center", gap: 4 }}>
                        <Check size={12} /> Approve
                      </button>
                      <button onClick={() => rejectConf(c.id)}
                        style={{ flex: 1, background: "#FF1744", color: "white", border: "none",
                                 borderRadius: 0, padding: "6px 10px", fontSize: 11, fontWeight: 600, cursor: "pointer",
                                 display: "flex", alignItems: "center", justifyContent: "center", gap: 4 }}>
                        <XCircle size={12} /> Reject
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div style={{ borderTop: "1px solid #161C24", padding: 10, display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <input ref={fileImgRef} type="file" accept="image/*" style={{ display: "none" }}
                     onChange={e => e.target.files?.[0] && uploadImage(e.target.files[0])} />
              <input ref={filePdfRef} type="file" accept="application/pdf" style={{ display: "none" }}
                     onChange={e => e.target.files?.[0] && uploadPdf(e.target.files[0])} />

              <button onClick={() => fileImgRef.current?.click()} title="Upload image"
                style={{ background: "transparent", border: "1px solid #161C24", color: "#8A99A8",
                         borderRadius: 0, padding: "6px 8px", cursor: "pointer" }}>
                <ImageIcon size={14} />
              </button>
              <button onClick={() => filePdfRef.current?.click()} title="Upload PDF"
                style={{ background: "transparent", border: "1px solid #161C24", color: "#8A99A8",
                         borderRadius: 0, padding: "6px 8px", cursor: "pointer" }}>
                <FileText size={14} />
              </button>
              <button onClick={() => setWakeEnabled(v => !v)} title={wakeEnabled ? "Wake word ON" : "Wake word OFF"}
                style={{ background: wakeActive ? "#00E67640" : wakeEnabled ? "#FFC10720" : "transparent",
                         border: "1px solid #161C24",
                         color: wakeEnabled ? "#FFC107" : "#8A99A8",
                         borderRadius: 0, padding: "6px 8px", cursor: "pointer" }}>
                <Radio size={14} />
              </button>
              <button onClick={() => setVoiceOn(v => !v)} title={voiceOn ? "Voice ON" : "Voice OFF"}
                style={{ background: voiceOn ? "#00E67620" : "transparent", border: "1px solid #161C24",
                         color: voiceOn ? "#00E676" : "#8A99A8", borderRadius: 0, padding: "6px 8px", cursor: "pointer" }}>
                <Volume2 size={14} />
              </button>
              <button
                onMouseDown={() => startRecording(false)}
                onMouseUp={stopRecording}
                onMouseLeave={() => recording && stopRecording()}
                title="Hold to record"
                style={{ background: recording ? "#FF174420" : "transparent", border: "1px solid #161C24",
                         color: recording ? "#FF1744" : "#8A99A8", borderRadius: 0, padding: "6px 8px", cursor: "pointer" }}>
                {recording ? <MicOff size={14} /> : <Mic size={14} />}
              </button>
              <input
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={e => e.key === "Enter" && sendText()}
                placeholder={recording ? "Listening..." : "Ask anything…"}
                disabled={busy}
                style={{
                  flex: 1, minWidth: 100, background: "#151A24", border: "1px solid #161C24",
                  borderRadius: 0, padding: "8px 10px", color: "#E0E6ED",
                  fontSize: 12, outline: "none",
                }}
              />
              <button onClick={() => sendText()} disabled={busy || !input.trim()}
                style={{
                  background: "#FFC107", border: "none", color: "white",
                  borderRadius: 0, padding: "0 12px", cursor: "pointer",
                  opacity: busy || !input.trim() ? 0.4 : 1,
                }}>
                <Send size={14} />
              </button>
            </div>
          </div>
        )}
      </>
    </>
  );
}