"use client";

import { useEffect, useRef, useState } from "react";

function isMicPermissionError(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const name = String((err as { name?: string }).name || "");
  return (
    name === "NotAllowedError" ||
    name === "PermissionDeniedError" ||
    name === "NotFoundError" ||
    name === "SecurityError"
  );
}

export function useWakeWord(enabled: boolean, onWake: () => void) {
  const [active, setActive] = useState(false);
  const [score, setScore] = useState(0);
  const [micBlocked, setMicBlocked] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const procRef = useRef<ScriptProcessorNode | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastMsgRef = useRef<number>(Date.now());
  const onWakeRef = useRef(onWake);
  const cancelledRef = useRef(false);

  onWakeRef.current = onWake;

  function cleanup() {
    try {
      wsRef.current?.close();
    } catch {
      /* ignore */
    }
    try {
      procRef.current?.disconnect();
    } catch {
      /* ignore */
    }
    try {
      streamRef.current?.getTracks().forEach((t) => t.stop());
    } catch {
      /* ignore */
    }
    try {
      void ctxRef.current?.close();
    } catch {
      /* ignore */
    }
    wsRef.current = null;
    procRef.current = null;
    streamRef.current = null;
    ctxRef.current = null;
  }

  useEffect(() => {
    cancelledRef.current = false;

    if (!enabled || micBlocked) {
      if (reconnectRef.current) {
        clearTimeout(reconnectRef.current);
        reconnectRef.current = null;
      }
      cleanup();
      setActive(false);
      return;
    }

    async function connect() {
      if (cancelledRef.current || !enabled || micBlocked) return;

      try {
        if (!navigator.mediaDevices?.getUserMedia) {
          console.warn("[WakeWord] getUserMedia not available — wake word off");
          setMicBlocked(true);
          return;
        }

        if (!streamRef.current) {
          let stream: MediaStream;
          try {
            stream = await navigator.mediaDevices.getUserMedia({
              audio: {
                sampleRate: 16000,
                channelCount: 1,
                echoCancellation: false,
                noiseSuppression: false,
                autoGainControl: true,
              },
            });
          } catch (micErr) {
            // Never rethrow — stops Next.js overlay / navigation lock
            if (isMicPermissionError(micErr)) {
              console.warn(
                "[WakeWord] Microphone permission denied — continuing without wake word"
              );
              setMicBlocked(true);
            } else {
              console.warn("[WakeWord] Mic init failed:", micErr);
            }
            cleanup();
            setActive(false);
            return;
          }

          if (cancelledRef.current) {
            stream.getTracks().forEach((t) => t.stop());
            return;
          }

          streamRef.current = stream;
          const ctx = new AudioContext({ sampleRate: 16000 });
          ctxRef.current = ctx;
          const src = ctx.createMediaStreamSource(stream);
          const proc = ctx.createScriptProcessor(4096, 1, 1);
          procRef.current = proc;
          src.connect(proc);
          proc.connect(ctx.destination);

          proc.onaudioprocess = (e) => {
            const ws = wsRef.current;
            if (!ws || ws.readyState !== WebSocket.OPEN) return;
            try {
              const f32 = e.inputBuffer.getChannelData(0);
              const inRate = ctx.sampleRate;
              const outRate = 16000;
              const ratio = inRate / outRate;
              const outLen = Math.floor(f32.length / ratio);
              const i16 = new Int16Array(outLen);
              for (let i = 0; i < outLen; i++) {
                const s = Math.max(-1, Math.min(1, f32[Math.floor(i * ratio)]));
                i16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
              }
              ws.send(i16.buffer);
            } catch {
              /* ignore send errors */
            }
          };
        }

        const ws = new WebSocket(`ws://127.0.0.1:8000/assistant/ws/wake`);
        ws.binaryType = "arraybuffer";
        wsRef.current = ws;

        ws.onopen = () => {
          lastMsgRef.current = Date.now();
        };

        ws.onmessage = (evt) => {
          lastMsgRef.current = Date.now();
          try {
            const d = JSON.parse(String(evt.data));
            setScore(Number(d.score) || 0);
            if (d.triggered) {
              setActive(true);
              try {
                onWakeRef.current();
              } catch {
                /* ignore wake callback errors */
              }
              setTimeout(() => setActive(false), 1500);
            }
          } catch {
            /* ignore bad payloads */
          }
        };

        ws.onclose = () => {
          if (!cancelledRef.current && enabled && !micBlocked) {
            reconnectRef.current = setTimeout(() => {
              void connect();
            }, 1500);
          }
        };

        ws.onerror = () => {
          try {
            ws.close();
          } catch {
            /* ignore */
          }
        };
      } catch (e) {
        // Top-level safety net — never crash the app
        if (isMicPermissionError(e)) {
          console.warn("[WakeWord] Permission denied — wake word disabled");
          setMicBlocked(true);
          cleanup();
          return;
        }
        console.warn("[WakeWord] connect error:", e);
        if (!cancelledRef.current && enabled && !micBlocked) {
          reconnectRef.current = setTimeout(() => {
            void connect();
          }, 3000);
        }
      }
    }

    void connect();

    const watchdog = setInterval(() => {
      if (!enabled || micBlocked || cancelledRef.current) return;
      if (Date.now() - lastMsgRef.current > 20000) {
        lastMsgRef.current = Date.now();
        try {
          wsRef.current?.close();
        } catch {
          /* ignore */
        }
      }
    }, 5000);

    return () => {
      cancelledRef.current = true;
      clearInterval(watchdog);
      if (reconnectRef.current) {
        clearTimeout(reconnectRef.current);
        reconnectRef.current = null;
      }
      cleanup();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- onWake via ref
  }, [enabled, micBlocked]);

  return { active, score, micBlocked };
}