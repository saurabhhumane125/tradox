"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { isAxiosError, isCancel } from "axios";
import { ArrowUpRight, Check, Loader2, MessageSquare, Mic, Plus, Send, Square, Volume2, VolumeX, X } from "lucide-react";
import { api, endpoints } from "@/lib/api";
import { useTradingStore } from "@/store/tradingStore";
import { LiveVoice } from "@/lib/liveVoice";
import CopilotVoiceOrb from "./CopilotVoiceOrb";
import type { Stock } from "@/types/stock";

type Phase = "idle" | "permission" | "recording" | "transcribing" | "answering";
type Source = { id: number; label: string; endpoint: string; fetched_at: string; available: boolean; href?: string | null };
type Message = { role: "user" | "assistant"; content: string; sources?: Source[]; liveId?: string };
type Status = { configured: boolean; provider: string; read_only: boolean; voice: string; voice_gender: string; live_voice?: boolean };
type PaperReview = { id: string; symbol: string; side: "BUY" | "SELL"; quantity: number; reference_price: number; estimated_fill_price: number; estimated_fees: number; estimated_notional: number; price_source: string; price_as_of: string; expires_at: string; state: string };
type UIAction = { type: string; path: string; symbol?: string | null };
type Answer = { session_id: string; reply: string; sources: Source[]; pending_orders?: PaperReview[]; ui_actions?: UIAction[]; cancelled_reviews?: string[] };
const BASE = "/assistant/copilot";
const TIMEFRAMES = ["day", "1minute", "5minute", "15minute", "30minute"];
const PAGES = ["/", "/screener", "/paper-trading", "/news", "/audit", "/backtest", "/monitoring", "/settings"];

function errorText(error: unknown) {
  if (isAxiosError(error) && typeof error.response?.data?.detail === "string") return error.response.data.detail;
  return "The assistant could not complete this request. Check the connection and try again.";
}

function Reply({ text }: { text: string }) {
  return <>{text.split(/(\*\*[^*]+\*\*)/g).map((part, i) => part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : part)}</>;
}

export default function CopilotWidget() {
  const queryClient = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const routeSymbol = pathname.startsWith("/stock/") ? decodeURIComponent(pathname.split("/")[2] || "") : "";
  const chartTimeframe = useTradingStore(store => store.selectedTimeframe);
  const [open, setOpen] = useState(false);
  const [symbol, setSymbol] = useState(routeSymbol);
  const [timeframe, setTimeframe] = useState("day");
  const [includePaper, setIncludePaper] = useState(false);
  const [allowOrders, setAllowOrders] = useState(true);
  const [reviews, setReviews] = useState<PaperReview[]>([]);
  const [reviewNow, setReviewNow] = useState(Date.now);
  const [confirming, setConfirming] = useState(false);
  const orderBusy = useRef(false);
  const [voiceOn, setVoiceOn] = useState(true);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [session, setSession] = useState<string | null>(null);
  const [phase, setPhaseState] = useState<Phase>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [seconds, setSeconds] = useState(0);
  const [speaking, setSpeaking] = useState(false);
  const [preparingAudio, setPreparingAudio] = useState(false);
  const [micSupported, setMicSupported] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const mounted = useRef(true);
  const opened = useRef(false);
  const phaseRef = useRef<Phase>("idle");
  const request = useRef<AbortController | null>(null);
  const audioRequest = useRef<AbortController | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const audioUrl = useRef<string | null>(null);
  const media = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const discardRecording = useRef(false);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const voiceRef = useRef(true);
  const live = useRef<LiveVoice | null>(null);
  const [liveState, setLiveState] = useState<"off" | "connecting" | "listening" | "thinking" | "speaking">("off");
  const [liveSupported, setLiveSupported] = useState(false);
  const liveTurn = useRef(0);
  const liveSources = useRef<Source[]>([]);
  const liveActions = useRef(new Set<string>());

  const status = useQuery<Status>({ queryKey: ["copilot-status"], enabled: open,
    queryFn: async () => (await api.get(`${BASE}/status`, { timeout: 5000 })).data,
    staleTime: 5000, refetchInterval: open ? 15000 : false, retry: false });
  const universe = useQuery<{ stocks: Stock[] }>({ queryKey: ["universe"], enabled: open,
    queryFn: async () => (await api.get(endpoints.universe)).data, staleTime: 60000 });
  const configured = status.data?.configured === true && !status.isError;
  const liveActive = liveState !== "off";
  const busy = phase !== "idle" || confirming || liveActive;

  function endLive() { live.current?.stop(); live.current = null; }

  function applyActions(actions: UIAction[]) {
    for (const action of actions) {
      if (action.type !== "navigate" || !(PAGES.includes(action.path) || /^\/stock\/[A-Za-z0-9&_.-]+$/.test(action.path))) continue;
      if (action.symbol) setSymbol(action.symbol);
      router.push(action.path);
    }
  }

  async function startLive() {
    if (live.current || phaseRef.current !== "idle" || orderBusy.current || !configured) return;
    stopAudio(); setError(""); setNotice(""); setLiveState("connecting");
    liveTurn.current++; liveSources.current = []; liveActions.current.clear();
    const call = new LiveVoice(event => {
      if (!mounted.current || !opened.current || live.current !== call) return;
      if (event.type === "ready") { setSession(event.session_id || null); setLiveState("listening"); }
      if (event.type === "audio") setLiveState("speaking");
      if (event.type === "user_speech_end") setLiveState("thinking");
      if (event.type === "new_user_turn") { liveTurn.current++; liveSources.current = []; liveActions.current.clear(); setError(""); setNotice(""); }
      if (event.type === "order_error") { setError(event.message || "I couldn't create that order review. Please repeat the stock and quantity."); setNotice(""); }
      if (["local_speech", "interrupted", "playback_idle"].includes(event.type)) setLiveState("listening");
      if (event.type === "transcript" && event.text && event.role) {
        const role = event.role;
        const id = `live-${liveTurn.current}-${role}`;
        const sources = liveSources.current;
        setMessages(current => {
          const index = current.findIndex(message => message.liveId === id);
          if (index < 0) return [...current, { role, content: event.text!, liveId: id, sources: role === "assistant" ? sources : undefined }];
          return current.map((message, i) => i === index ? { ...message, content: message.content + event.text } : message);
        });
      }
      if (event.type === "evidence") {
        if (event.order_details) setNotice(event.order_details.missing.includes("quantity")
          ? `How many shares${event.order_details.symbol ? ` of ${event.order_details.symbol}` : ""} would you like to ${event.order_details.side || "trade"}? Say the quantity.`
          : "Which stock would you like to trade? Say its name or ticker.");
        if (event.pending_orders?.length) { setNotice(""); setError(""); }
        liveSources.current = (event.sources || []) as Source[];
        const id = `live-${liveTurn.current}-assistant`;
        const sources = liveSources.current;
        setMessages(current => current.map(message => message.liveId === id ? { ...message, sources } : message));
        setReviews(current => [...new Map([...((event.pending_orders || []) as PaperReview[]), ...current].map(review => [review.id, review])).values()].filter(review => !(event.cancelled_reviews || []).includes(review.id)));
        const actions = (event.ui_actions || []).filter(action => !liveActions.current.has(action.path));
        actions.forEach(action => liveActions.current.add(action.path));
        applyActions(actions);
      }
      if (event.type === "turn_complete") { liveTurn.current++; liveSources.current = []; liveActions.current.clear(); }
    }, message => {
      if (live.current === call) live.current = null;
      if (mounted.current) { setLiveState("off"); if (message) setError(message); }
    });
    live.current = call;
    const url = new URL(`${BASE}/voice/live`, api.defaults.baseURL || window.location.origin);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const page = routeSymbol ? "/stock" : PAGES.includes(pathname) ? pathname : "/";
    await call.start(url.toString(), { session_id: session, symbol: symbol || null, timeframe, page,
      include_paper: includePaper, allow_paper_orders: allowOrders });
  }

  function setPhase(next: Phase) { phaseRef.current = next; setPhaseState(next); }

  const stopAudio = useCallback(() => {
    audioRequest.current?.abort(); audioRequest.current = null;
    if (audio.current) { audio.current.pause(); audio.current.onended = null; audio.current.onerror = null; audio.current = null; }
    if (audioUrl.current) { URL.revokeObjectURL(audioUrl.current); audioUrl.current = null; }
    if (mounted.current) { setSpeaking(false); setPreparingAudio(false); }
  }, []);

  const releaseMic = useCallback(() => {
    if (timer.current) { clearInterval(timer.current); timer.current = null; }
    stream.current?.getTracks().forEach(track => track.stop()); stream.current = null;
  }, []);

  function stopRecording(discard = false) {
    discardRecording.current = discard;
    if (media.current && media.current.state !== "inactive") media.current.stop();
    releaseMic();
  }

  function close() {
    endLive();
    opened.current = false; setOpen(false);
    request.current?.abort(); request.current = null;
    stopRecording(true); stopAudio(); setPhase("idle");
    launcher.current?.focus();
  }

  useEffect(() => {
    mounted.current = true;
    setMicSupported(typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia);
    setLiveSupported(typeof AudioWorkletNode !== "undefined" && !!navigator.mediaDevices?.getUserMedia);
    return () => {
      mounted.current = false; opened.current = false; discardRecording.current = true;
      live.current?.stop(); live.current = null;
      request.current?.abort(); stopAudio();
      if (media.current?.state === "recording") media.current.stop();
      releaseMic();
    };
  }, [releaseMic, stopAudio]);

  useEffect(() => {
    setSymbol(routeSymbol);
    setTimeframe(routeSymbol && TIMEFRAMES.includes(chartTimeframe) ? chartTimeframe : "day");
    live.current?.updateContext({ symbol: routeSymbol || null,
      timeframe: routeSymbol && TIMEFRAMES.includes(chartTimeframe) ? chartTimeframe : "day",
      page: routeSymbol ? "/stock" : PAGES.includes(pathname) ? pathname : "/" });
  }, [routeSymbol, chartTimeframe, pathname]);

  useEffect(() => {
    if (open) input.current?.focus();
  }, [open]);
  useEffect(() => { transcript.current?.scrollTo({ top: transcript.current.scrollHeight, behavior: "instant" }); }, [messages, phase]);
  useEffect(() => {
    if (!reviews.length) return;
    const ticker = setInterval(() => setReviewNow(Date.now()), 1000);
    return () => clearInterval(ticker);
  }, [reviews.length]);

  async function speak(text: string) {
    stopAudio();
    const controller = new AbortController(); audioRequest.current = controller;
    setPreparingAudio(true);
    try {
      const readable = text.length > 1800 ? text.slice(0, 1750).replace(/\s+\S*$/, "") + "." : text;
      const response = await api.post(`${BASE}/voice/speak`, { text: readable },
        { responseType: "blob", signal: controller.signal, timeout: 95000 });
      if (controller.signal.aborted || !mounted.current || !opened.current) return;
      const url = URL.createObjectURL(response.data); audioUrl.current = url;
      const player = new Audio(url); audio.current = player;
      player.onended = stopAudio;
      player.onerror = () => { stopAudio(); setError("Voice audio could not be played. The written answer is still available."); };
      setPreparingAudio(false); setSpeaking(true);
      try { await player.play(); }
      catch { setSpeaking(false); setNotice("Your browser paused audio. Press Play voice to listen."); }
    } catch (failure) {
      if (!controller.signal.aborted && mounted.current && opened.current) {
        // Audio error bodies are blobs; decode the backend's safe error message.
        let detail = "Male voice is unavailable. Check speech-model access; the written answer is still available.";
        if (isAxiosError(failure) && failure.response?.data instanceof Blob) {
          try { const body = JSON.parse(await failure.response.data.text()); if (typeof body.detail === "string") detail = body.detail; } catch { /* Keep safe fallback. */ }
        }
        setError(detail);
      }
      if (audioRequest.current === controller) stopAudio();
    }
  }

  async function send(override?: string) {
    const text = (override ?? draft).trim();
    if (!text || !configured || phaseRef.current !== "idle" || orderBusy.current || live.current) return;
    setPhase("answering"); setError(""); setNotice(""); stopAudio();
    setDraft(""); setMessages(current => [...current, { role: "user", content: text }]);
    const controller = new AbortController(); request.current = controller;
    try {
      const page = routeSymbol ? "/stock" : PAGES.includes(pathname) ? pathname : "/";
      const response = await api.post<Answer>(`${BASE}/chat`, { message: text, session_id: session,
        symbol: symbol || null, timeframe, page, include_paper: includePaper, allow_paper_orders: allowOrders },
        { signal: controller.signal, timeout: 95000 });
      if (controller.signal.aborted || !mounted.current || !opened.current) return;
      setSession(response.data.session_id);
      setReviews(current => [...(response.data.pending_orders || []), ...current].filter(review => !(response.data.cancelled_reviews || []).includes(review.id)));
      applyActions(response.data.ui_actions || []);
      setMessages(current => [...current, { role: "assistant", content: response.data.reply, sources: response.data.sources }]);
      if (voiceRef.current) void speak(response.data.reply);
    } catch (failure) {
      if (!isCancel(failure) && !controller.signal.aborted && mounted.current && opened.current) {
        setError(errorText(failure)); setDraft(text);
      }
    } finally {
      if (request.current === controller && mounted.current) { request.current = null; setPhase("idle"); input.current?.focus(); }
    }
  }

  async function reviewAction(review: PaperReview, confirm: boolean) {
    if (!session || orderBusy.current || phaseRef.current !== "idle") return;
    live.current?.interrupt();
    orderBusy.current = true; setConfirming(true); setError(""); stopAudio();
    try {
      const response = await api.post(`${BASE}/orders/${review.id}/${confirm ? "confirm" : "cancel"}`,
        { session_id: session }, { timeout: 95000, headers: { "X-Tradox-Order-Review": "confirm" } });
      const order = response.data.order;
      setReviews(current => current.filter(item => item.id !== review.id));
      const result = order ? `Paper ${order.side || review.side} ${order.symbol || review.symbol}: ${order.status}. Filled ${order.executed_qty ?? 0} shares${order.executed_price ? ` at ₹${order.executed_price}` : ""}.${order.reason ? ` ${order.reason}` : ""}` : "Paper order review cancelled.";
      setMessages(current => [...current, { role: "assistant", content: result }]);
      for (const key of ["portfolio", "orders", "history", "performance"]) void queryClient.invalidateQueries({ queryKey: [key, "manual"] });
    } catch (failure) {
      setError(`${errorText(failure)} If the connection failed, inspect the paper desk. Retrying this same review cannot submit a second order.`);
    } finally { orderBusy.current = false; if (mounted.current) setConfirming(false); }
  }

  async function startRecording() {
    if (!configured || !micSupported || phaseRef.current !== "idle" || orderBusy.current || live.current) return;
    setPhase("permission"); setError(""); setNotice(""); stopAudio(); discardRecording.current = false;
    try {
      const recordingStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      if (!opened.current || !mounted.current || discardRecording.current) { recordingStream.getTracks().forEach(t => t.stop()); return; }
      stream.current = recordingStream;
      const mimeType = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find(type => MediaRecorder.isTypeSupported(type));
      const recorder = mimeType ? new MediaRecorder(recordingStream, { mimeType }) : new MediaRecorder(recordingStream);
      media.current = recorder;
      const chunks: Blob[] = [];
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => { discardRecording.current = true; releaseMic(); setPhase("idle"); setError("Recording failed. Please try again or type your question."); };
      recorder.onstop = async () => {
        releaseMic(); media.current = null;
        if (discardRecording.current || !mounted.current || !opened.current) return;
        setPhase("transcribing");
        const controller = new AbortController(); request.current = controller;
        try {
          const type = recorder.mimeType || "audio/webm";
          const blob = new Blob(chunks, { type });
          if (!blob.size) { setNotice("No recording was captured. Please try again."); return; }
          const form = new FormData(); form.append("audio", blob, type.includes("mp4") ? "recording.m4a" : type.includes("ogg") ? "recording.ogg" : "recording.webm");
          const response = await api.post<{ text: string }>(`${BASE}/voice/transcribe`, form, { signal: controller.signal, timeout: 95000 });
          if (controller.signal.aborted || !mounted.current || !opened.current) return;
          if (response.data.text.trim()) { setDraft(response.data.text); setNotice("Transcript ready. Review it, then press Send."); }
          else setNotice("No clear speech detected. Try again or type your question.");
        } catch (failure) {
          if (!controller.signal.aborted && mounted.current && opened.current) setError(errorText(failure));
        } finally {
          if (request.current === controller && mounted.current) { request.current = null; setPhase("idle"); input.current?.focus(); }
        }
      };
      recorder.start(); setSeconds(0); setPhase("recording");
      const began = Date.now();
      timer.current = setInterval(() => { const elapsed = Math.floor((Date.now()-began)/1000); setSeconds(elapsed); if (elapsed >= 30) stopRecording(); }, 250);
    } catch (failure) {
      releaseMic();
      if (!opened.current || !mounted.current) return;
      setPhase("idle");
      const name = failure instanceof DOMException ? failure.name : "";
      setError(name === "NotAllowedError" ? "Microphone permission was denied. Allow it in your browser or type your question." : "Microphone is unavailable. Check your device or type your question.");
    }
  }

  function newChat() { if (orderBusy.current) return; endLive(); setReviews([]); stopAudio(); setMessages([]); setSession(null); setDraft(""); setError(""); setNotice(""); input.current?.focus(); }
  function toggleVoice() { const next = !voiceOn; setVoiceOn(next); voiceRef.current = next; if (!next) stopAudio(); }
  const phaseLabel = phase === "answering" ? "Checking your question and relevant data…" : phase === "permission" ? "Requesting microphone permission…" : phase === "transcribing" ? "Transcribing your recording…" : phase === "recording" ? `Recording ${seconds}s / 30s — stop to review` : "";
  const suggestions = symbol ? [`Explain ${symbol}'s stored signal`, `Compare ${symbol}'s swing forecasts`, `What is the news context for ${symbol}?`] : ["Explain the five prediction brains", "Show stored BUY candidates", "What is the latest institutional context?", "How should I read the forecast audit?"];

  return <>
    <button ref={launcher} className="copilot-launcher" onClick={() => { opened.current = true; setOpen(true); }} aria-label="Open Tradox Copilot" aria-expanded={open} aria-controls="tradox-copilot" hidden={open}><MessageSquare size={16} /><span>Ask Tradox</span><span className="copilot-launcher-dot" /></button>
    {open && <section id="tradox-copilot" className={`copilot-panel ${liveActive ? "copilot-in-call" : ""} ${reviews.length ? "copilot-has-orders" : ""}`} role="dialog" aria-labelledby="copilot-title" onKeyDown={event => { if (event.key === "Escape") { event.stopPropagation(); close(); } }}>
      <header className="copilot-header"><div className="copilot-mark mono">TX</div><div className="copilot-title"><h2 id="copilot-title">Tradox Copilot</h2><span>Research &amp; paper desk <span className="copilot-readonly">PAPER ONLY</span></span></div><button className="btn-ghost" onClick={newChat} disabled={busy} aria-label="Start new copilot chat" title="New chat"><Plus size={16} /></button><button className="btn-ghost" onClick={close} aria-label="Close copilot"><X size={16} /></button></header>
      <div className="copilot-context"><label htmlFor="copilot-symbol">Context</label><select id="copilot-symbol" value={symbol} onChange={event => setSymbol(event.target.value)} disabled={busy}><option value="">Whole workspace</option>{universe.data?.stocks.map(stock => <option key={stock.symbol} value={stock.symbol}>{stock.symbol}</option>)}</select><select aria-label="Copilot timeframe" value={timeframe} onChange={event => setTimeframe(event.target.value)} disabled={busy}>{TIMEFRAMES.map(tf => <option key={tf} value={tf}>{tf === "day" ? "1D" : tf.replace("minute", "m")}</option>)}</select><span className={configured ? "copilot-connected" : "muted"}>{configured ? `${(status.data?.provider || "AI").toUpperCase()} CONFIGURED` : "SETUP"}</span></div>
      <div className="copilot-messages" ref={transcript} role="log" aria-label="Copilot conversation" aria-live="polite" aria-relevant="additions text">
        {!configured && <div className="copilot-setup"><span>{status.isPending ? "Checking copilot configuration…" : status.isError ? "Copilot API is unavailable. Restart the backend after installing this update." : "Add COPILOT_GEMINI_API_KEY to the project .env to enable Gemini chat and male voice. Keep it out of frontend variables."}</span><button className="btn-ghost" onClick={() => { void status.refetch(); }} disabled={status.isFetching}>Check connection</button></div>}
        {!messages.length && <div className="copilot-welcome"><span className="overview-section-kicker">CONTEXT BEFORE CONCLUSIONS</span><h3>Your desk.<br />One conversation.</h3><p>Research a stock, inspect your forecasts, or prepare a paper trade. Ask naturally.</p><div className="copilot-suggestions">{suggestions.map(question => <button key={question} disabled={!configured || busy} onClick={() => { void send(question); }}>{question}<ArrowUpRight size={12} /></button>)}</div></div>}
        {messages.map((message, index) => <article className={`copilot-message copilot-message-${message.role}`} key={index}><div className="copilot-message-label"><span>{message.role === "user" ? "YOU" : "TRADOX"}</span>{message.role === "assistant" && <button className="btn-ghost" onClick={() => { void speak(message.content); }} disabled={preparingAudio || liveActive} aria-label={`Read assistant reply ${index+1} aloud`} title="Read with male voice"><Volume2 size={12} /></button>}</div><div className="copilot-message-text"><Reply text={message.content} /></div>{!!message.sources?.length && <details className="copilot-sources"><summary>{message.sources.length} checked source{message.sources.length === 1 ? "" : "s"}</summary>{message.sources.map(source => { const href = source.href && (PAGES.includes(source.href) || /^\/stock\/[A-Za-z0-9&_.-]+$/.test(source.href)) ? source.href : null; return <div className={source.available ? "" : "price-down"} key={source.id}><span className="mono">[{source.id}]</span>{href ? <Link href={href}>{source.label}<ArrowUpRight size={10} /></Link> : <span>{source.label}</span>}<span className="muted">{source.available ? `fetched ${new Date(source.fetched_at).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" })} IST` : "unavailable"}</span></div>; })}<p>Fetch time is not the market-data timestamp. Check the answer’s as-of dates.</p></details>}</article>)}

        {phaseLabel && <div className="copilot-phase" role="status">{phase === "recording" ? <span className="copilot-record-dot" /> : <Loader2 size={13} className="animate-spin" />}{phaseLabel}</div>}
      </div>
      {!!reviews.length && <div className="copilot-order-dock" aria-label="Copilot paper order confirmations">
        {reviews.map(review => <article className="copilot-order-review" key={review.id}>
          <div className="copilot-message-label"><span>PAPER ORDER REVIEW</span><span className={review.side === "BUY" ? "price-up" : "price-down"}>{review.side}</span></div>
          <strong className="mono">{review.quantity} shares / {review.symbol} / MARKET</strong>
          <dl><div><dt>Estimated fill</dt><dd>INR {review.estimated_fill_price.toLocaleString("en-IN")}</dd></div><div><dt>Notional / fees</dt><dd>INR {review.estimated_notional.toLocaleString("en-IN")} / INR {review.estimated_fees}</dd></div></dl>
          <p>{review.price_source}<br />As of {review.price_as_of}. Simulated full fill with fees and slippage. Cash and owned shares are checked. No real money.</p>
          <p>Review expires {new Date(review.expires_at).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit" })} IST.</p>
          <div><button className="btn-primary" disabled={phase !== "idle" || confirming || !allowOrders || Date.parse(review.expires_at) <= reviewNow} onClick={() => { void reviewAction(review, true); }}>{confirming ? "Processing..." : Date.parse(review.expires_at) <= reviewNow ? "Review expired" : `Confirm ${review.side}`}</button><button className="btn-ghost" disabled={phase !== "idle" || confirming} onClick={() => { void reviewAction(review, false); }}>Cancel</button></div>
        </article>)}
      </div>}
      {(error || notice) && <div className={`copilot-notice ${error ? "price-down" : "muted"}`} role={error ? "alert" : "status"}>{error || notice}</div>}
      {(speaking || preparingAudio || audio.current) && <div className="copilot-audio"><span>{preparingAudio ? "Preparing male voice…" : speaking ? "Speaking · male voice" : "Audio ready"}</span>{!speaking && !preparingAudio && <button className="btn-ghost" onClick={() => { void audio.current?.play().then(() => { setSpeaking(true); setNotice(""); }).catch(() => setError("Your browser blocked audio playback.")); }}>Play voice</button>}<button className="btn-ghost" onClick={stopAudio} aria-label="Stop voice playback"><Square size={11} /> Stop</button></div>}
      <CopilotVoiceOrb state={liveState} disabled={!liveActive && (!configured || !liveSupported || busy || !status.data?.live_voice)} onToggle={() => { if (liveActive) endLive(); else void startLive(); }} readLevels={() => live.current?.getLevels() || { input: 0, output: 0 }} />
      <label className="copilot-order-permission"><input type="checkbox" checked={allowOrders} disabled={busy} onChange={event => setAllowOrders(event.target.checked)} />Paper commands <span>Confirm every BUY / SELL here</span></label>
      <form className="copilot-compose" hidden={liveActive} onSubmit={event => { event.preventDefault(); void send(); }}><label className="sr-only" htmlFor="copilot-question">Your question</label><textarea ref={input} id="copilot-question" value={draft} onChange={event => setDraft(event.target.value)} maxLength={3000} placeholder={phase === "recording" ? "Recording… stop to review your words." : "Ask about this stock or your research…"} disabled={busy} rows={2} onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(); } }} /><div className="copilot-compose-actions"><button type="button" className={`btn-ghost ${voiceOn ? "copilot-connected" : ""}`} onClick={toggleVoice} disabled={liveActive} aria-pressed={voiceOn} aria-label={voiceOn ? "Turn spoken replies off" : "Turn male spoken replies on"}>{voiceOn ? <Volume2 size={14} /> : <VolumeX size={14} />}<span>Voice {voiceOn ? "on" : "off"}</span></button><label className="copilot-paper-share"><input type="checkbox" checked={includePaper || allowOrders} onChange={event => setIncludePaper(event.target.checked)} disabled={busy || allowOrders} />Include paper data</label><button type="button" className={`copilot-mic ${phase === "recording" ? "is-recording" : ""}`} disabled={!configured || !micSupported || (busy && phase !== "recording")} onClick={() => { if (phase === "recording") stopRecording(); else void startRecording(); }} aria-label={phase === "recording" ? "Stop recording and transcribe" : "Record voice question"} title={!micSupported ? "Microphone recording is not supported in this browser" : "Push to talk · 30 seconds maximum"}>{phase === "recording" ? <Square size={15} /> : <Mic size={15} />}</button><button type="submit" className="btn-primary copilot-send" disabled={!configured || busy || !draft.trim()} aria-label="Send copilot question"><Send size={14} /></button></div><div className="copilot-privacy"><Check size={10} />You send the question. You make the trade.</div><p className="copilot-data-note">Messages and requested context go to {status.data?.provider === "gemini" ? "Google Gemini" : "Groq"}. Microphone is on only during Record or Live voice. End call stops listening.</p></form>
    </section>}
  </>;
}
