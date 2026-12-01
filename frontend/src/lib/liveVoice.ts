/** Native full-duplex audio. Owns every mic track, socket and playback node. */
export type LiveEvent = {
  type: string; session_id?: string; role?: "user" | "assistant"; text?: string;
  message?: string; data?: string; sample_rate?: number;
  sources?: unknown[]; pending_orders?: unknown[];
  ui_actions?: { type: string; path: string; symbol?: string | null }[];
  cancelled_reviews?: string[];
  order_details?: { symbol?: string; side?: "BUY" | "SELL"; missing: string[] } | null;
};

export class LiveVoice {
  private socket: WebSocket | null = null;
  private context: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private capture: AudioWorkletNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private playback = new Set<AudioBufferSourceNode>();
  private cursor = 0;
  private stopped = false;
  private ready = false;
  private voiceFrames = 0;
  private suppressAudio = false;
  private quietFrames = 0;
  private speechActive = false;
  private noise = .006;
  private startupTimer: ReturnType<typeof setTimeout> | null = null;
  private analyser: AnalyserNode | null = null;
  private meter = new Uint8Array(256);
  private inputLevel = 0;

  constructor(private onEvent: (event: LiveEvent) => void, private onEnd: (message?: string) => void) {}

  async start(url: string, config: object) {
    try {
      this.context = new AudioContext({ latencyHint: "interactive" });
      await this.context.resume();
      const context = this.context;
      if (typeof context.createAnalyser === "function") {
        this.analyser = context.createAnalyser(); this.analyser.fftSize = 256;
        this.analyser.connect(context.destination);
      }
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: {
        echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1,
      } });
      if (this.stopped) { this.stream.getTracks().forEach(t => t.stop()); this.stream = null; return; }
      await context.audioWorklet.addModule("/audio/tradox-capture.js");
      if (this.stopped) return;
      this.source = context.createMediaStreamSource(this.stream);
      this.capture = new AudioWorkletNode(context, "tradox-capture");
      this.capture.port.onmessage = ({ data }: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) => {
        if (this.stopped || !this.ready || this.socket?.readyState !== WebSocket.OPEN) return;
        this.inputLevel = Math.min(1, data.rms * 7);
        const threshold = Math.max(.022, this.noise * 3.2);
        if (data.rms > threshold) {
          this.voiceFrames++; this.quietFrames = 0;
          if (this.voiceFrames >= 5 && !this.speechActive) { // One marker per utterance, not per word.
            this.speechActive = true;
            this.socket.send(JSON.stringify({ type: "speech_start" }));
            this.suppressAudio = true;
            this.interrupt();
            this.onEvent({ type: "local_speech" });
          }
        } else {
          this.voiceFrames = 0;
          if (!this.playback.size) this.noise = .98 * this.noise + .02 * data.rms;
          if (++this.quietFrames > 25) {
            this.suppressAudio = false;
            if (this.speechActive) {
              this.speechActive = false;
              this.socket.send(JSON.stringify({ type: "speech_end" }));
              this.onEvent({ type: "user_speech_end" });
            }
          }
        }
        if (this.socket.bufferedAmount > 64000) { this.stop("Connection too slow for live audio. Please reconnect."); return; }
        this.socket.send(data.pcm);
      };
      const socket = new WebSocket(url); this.socket = socket;
      this.startupTimer = setTimeout(() => this.stop("Live voice could not connect. Check Gemini Live access and try again."), 30000);
      socket.onopen = () => { if (!this.stopped) socket.send(JSON.stringify({ type: "start", ...config })); };
      socket.onmessage = event => {
        if (this.stopped) return;
        try {
          const packet = JSON.parse(event.data) as LiveEvent;
          if (packet.type === "ready") {
            if (this.startupTimer) clearTimeout(this.startupTimer);
            this.ready = true;
            this.source!.connect(this.capture!); this.capture!.connect(context.destination);
          } else if (packet.type === "audio" && packet.data) {
            if (this.suppressAudio) return;
            this.play(packet.data, packet.sample_rate || 24000);
          } else if (packet.type === "interrupted") {
            this.interrupt();
          } else if (packet.type === "error" || packet.type === "ending") {
            this.stop(packet.message || "Live voice ended."); return;
          }
          this.onEvent(packet);
        } catch { this.stop("Live voice received invalid audio. Please reconnect."); }
      };
      socket.onerror = () => this.stop("Live voice connection failed. Check the backend and Gemini Live access.");
      socket.onclose = () => this.stop("Live voice disconnected. Press Live voice to reconnect.");
    } catch (error) {
      this.stop(error instanceof DOMException && error.name === "NotAllowedError"
        ? "Microphone permission was denied. Allow it in your browser to use Live voice."
        : "Could not start live audio. Check your microphone and try again.");
    }
  }

  private play(encoded: string, rate: number) {
    const context = this.context;
    if (!context || context.state === "closed") return;
    const raw = atob(encoded);
    if (raw.length % 2 || raw.length > 1_000_000 || rate !== 24000) throw new Error("Invalid PCM");
    const buffer = context.createBuffer(1, raw.length / 2, rate);
    const samples = buffer.getChannelData(0);
    for (let i = 0; i < samples.length; i++) {
      const value = raw.charCodeAt(i * 2) | raw.charCodeAt(i * 2 + 1) << 8;
      samples[i] = (value >= 32768 ? value - 65536 : value) / 32768;
    }
    if (this.cursor - context.currentTime > 15) throw new Error("Playback backlog");
    const source = context.createBufferSource(); source.buffer = buffer; source.connect(this.analyser || context.destination);
    this.playback.add(source);
    source.onended = () => { this.playback.delete(source); source.disconnect(); if (!this.playback.size && !this.stopped) this.onEvent({ type: "playback_idle" }); };
    this.cursor = Math.max(context.currentTime + .025, this.cursor);
    source.start(this.cursor); this.cursor += buffer.duration;
  }

  interrupt() {
    for (const source of this.playback) { source.onended = null; try { source.stop(); } catch { /* already stopped */ } source.disconnect(); }
    this.playback.clear(); this.cursor = 0;
  }

  updateContext(config: { symbol: string | null; timeframe: string; page: string }) {
    if (!this.stopped && this.ready && this.socket?.readyState === WebSocket.OPEN)
      this.socket.send(JSON.stringify({ type: "context", ...config }));
  }

  getLevels() {
    let output = 0;
    if (this.analyser && this.playback.size) {
      this.analyser.getByteTimeDomainData(this.meter);
      for (const value of this.meter) output += ((value - 128) / 128) ** 2;
      output = Math.min(1, Math.sqrt(output / this.meter.length) * 5);
    }
    return { input: this.inputLevel, output };
  }

  stop(message?: string) {
    if (this.stopped) return;
    this.stopped = true; this.ready = false;
    if (this.startupTimer) clearTimeout(this.startupTimer);
    this.interrupt();
    if (this.capture) { this.capture.port.onmessage = null; this.capture.port.postMessage("stop"); this.capture.disconnect(); }
    this.source?.disconnect();
    this.analyser?.disconnect(); this.analyser = null; this.inputLevel = 0;
    this.stream?.getTracks().forEach(track => track.stop()); this.stream = null;
    if (this.context) { void this.context.close().catch(() => {}); this.context = null; }
    if (this.socket) {
      this.socket.onclose = null; this.socket.onerror = null; this.socket.onmessage = null; this.socket.onopen = null;
      if (this.socket.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify({ type: "stop" }));
      this.socket.close(); this.socket = null;
    }
    this.onEnd(message);
  }
}
