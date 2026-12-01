"use client";
import { useEffect, useRef } from "react";
import { createWS, type WSMessage, type ConnectionState } from "@/lib/websocket";
export function useWebSocket(path: string, onMessage: (msg: WSMessage) => void, enabled = true, onState?: (state: ConnectionState) => void) {
  const callback = useRef(onMessage);
  const stateCallback = useRef(onState);
  useEffect(() => { callback.current = onMessage; stateCallback.current = onState; });
  useEffect(() => {
    if (!enabled) return;
    const subscription = createWS(path, msg => callback.current(msg), undefined, state => stateCallback.current?.(state));
    return () => subscription.close();
  }, [path, enabled]);
}
