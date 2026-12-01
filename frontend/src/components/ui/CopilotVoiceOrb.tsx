"use client";

import { useEffect, useRef } from "react";
import { Mic, Square } from "lucide-react";

type State = "off" | "connecting" | "listening" | "thinking" | "speaking";
type Props = { state: State; disabled: boolean; onToggle: () => void; readLevels: () => { input: number; output: number } };

export default function CopilotVoiceOrb({ state, disabled, onToggle, readLevels }: Props) {
  const curves = useRef<(SVGPathElement | null)[]>([]);
  const levels = useRef(readLevels); levels.current = readLevels;
  const mode = useRef(state); mode.current = state;
  useEffect(() => {
    let frame = 0, last = 0, amplitude = 0;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    function draw(time: number) {
      if (time - last > 32 || reduced) {
        last = time;
        const level = levels.current();
        amplitude += (Math.max(level.input, level.output) - amplitude) * .2;
        const active = mode.current !== "off";
        const t = reduced ? 0 : time / 1000;
        for (let layer = 0; layer < curves.current.length; layer++) {
          let path = "";
          for (let point = 0; point <= 128; point++) {
            const angle = point / 128 * Math.PI * 2;
            const radius = 51 + (active ? 2 + amplitude * 16 : 1) * Math.sin(angle * 3 + t * .9 + layer * .8)
              + (active ? 1 + amplitude * 8 : .5) * Math.cos(angle * 5 - t * .7 + layer);
            const x = 100 + Math.cos(angle) * radius * (1 - layer * .09);
            const y = 100 + Math.sin(angle) * radius * (1 - layer * .035);
            path += `${point ? "L" : "M"}${x.toFixed(2)},${y.toFixed(2)}`;
          }
          curves.current[layer]?.setAttribute("d", path + "Z");
        }
      }
      if (!reduced) frame = requestAnimationFrame(draw);
    }
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, []);
  const active = state !== "off";
  const label = { off: "Talk to Tradox", connecting: "Connecting live voice...", listening: "Listening", thinking: "Thinking", speaking: "Speaking" }[state];
  return <div className={`copilot-live-bar copilot-voice-stage ${active ? "is-live" : ""}`}>
    <div className="copilot-orb-art" aria-hidden="true"><svg viewBox="0 0 200 200" fill="none">
      <circle cx="100" cy="100" r="76" stroke="currentColor" strokeOpacity=".1" />
      <circle cx="100" cy="100" r="72" stroke="currentColor" strokeOpacity=".08" strokeDasharray="1 8" />
      {[0, 1, 2, 3, 4].map(layer => <path key={layer} ref={node => { curves.current[layer] = node; }} stroke={layer % 2 ? "#D4F9E6" : "#00E676"} strokeWidth={layer === 0 ? 1.5 : 1} strokeOpacity={.8 - layer * .12} />)}
    </svg></div>
    <div className="copilot-voice-copy"><span className="copilot-voice-eyebrow">TRADOX / VOICE</span><strong role="status">{label}</strong><small>{state === "speaking" ? "Speak to interrupt. I'm still listening." : active ? "Microphone on. Talk naturally." : "Your research desk, in conversation."}</small></div>
    <button type="button" className="copilot-call-button" disabled={disabled} onClick={onToggle} aria-label={active ? "End live voice" : "Start live voice"}>{active ? <Square size={13} /> : <Mic size={14} />}{active ? "End call" : "Start conversation"}</button>
  </div>;
}
