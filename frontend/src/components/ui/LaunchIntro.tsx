"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export default function LaunchIntro({ children }: { children: React.ReactNode }) {
  const [active, setActive] = useState(true);
  const [leaving, setLeaving] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const exitStarted = useRef(false);
  const exitTimers = useRef<number[]>([]);
  const finish = useCallback(() => {
    exitTimers.current.forEach(window.clearTimeout);
    exitTimers.current = [];
    setActive(false);
  }, []);
  const blendIntoOverview = useCallback(() => {
    if (exitStarted.current) return;
    exitStarted.current = true;
    // Hold the final brand frame briefly, then crossfade both layers together.
    exitTimers.current.push(window.setTimeout(() => setLeaving(true), 250));
    exitTimers.current.push(window.setTimeout(finish, 1450));
  }, [finish]);

  useEffect(() => () => {
    exitTimers.current.forEach(window.clearTimeout);
  }, []);

  useEffect(() => {
    if (!active) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      finish();
      return;
    }
    const player = video.current;
    let disposed = false;
    const playMuted = () => {
      if (!player || disposed) return;
      player.muted = true;
      void player.play().catch(() => { if (!disposed) finish(); });
    };
    // Try audible playback first. Browser autoplay policy may require a gesture.
    if (player) {
      player.muted = false;
      void player.play().catch(playMuted);
    }
    const enableSound = () => {
      if (!player || disposed || exitStarted.current || !player.muted) return;
      player.muted = false;
      player.currentTime = 0;
      void player.play().catch(playMuted);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") finish();
      else enableSound();
    };
    // A failed download or blocked player must never hold up the terminal.
    const timeout = window.setTimeout(finish, 12000);
    window.addEventListener("keydown", escape);
    window.addEventListener("pointerdown", enableSound);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      disposed = true;
      window.clearTimeout(timeout);
      window.removeEventListener("keydown", escape);
      window.removeEventListener("pointerdown", enableSound);
      document.body.style.overflow = previousOverflow;
    };
  }, [active, finish]);

  useEffect(() => {
    if (!active) document.getElementById("main-content")?.focus({ preventScroll: true });
  }, [active]);

  return <>
    <div inert={active} className={`launch-content${leaving || !active ? " is-revealed" : ""}`}>{children}</div>
    {active && <section className={`launch-intro${leaving ? " is-leaving" : ""}`} role="dialog" aria-modal="true" aria-label="Welcome to Tradox">
      <h1 className="sr-only">TRADOX. Clarity before every trade.</h1>
      <video ref={video} className="launch-intro-video" playsInline
        preload="auto" aria-hidden="true" onEnded={blendIntoOverview} onError={finish}>
        <source src="/intro/tradox-intro.mp4" type="video/mp4" />
      </video>
    </section>}
  </>;
}
