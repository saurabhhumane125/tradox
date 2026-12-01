const WS_BASE = process.env.NEXT_PUBLIC_WS_URL || "ws://127.0.0.1:8000";
export type WSMessage = { type: string; data: unknown };
export type ConnectionState = "connecting" | "connected" | "disconnected";

export function createWS(path: string, onMessage: (msg: WSMessage) => void, onError?: () => void, onState?: (state: ConnectionState) => void): { close: () => void } {
  let socket: WebSocket | undefined;
  let disposed = false;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let attempts = 0;
  const connect = () => {
    if (disposed) return;
    onState?.("connecting");
    socket = new WebSocket(`${WS_BASE}${path}`);
    socket.onopen = () => { attempts = 0; onState?.("connected"); };
    socket.onmessage = (event) => {
      let message: unknown;
      try { message = JSON.parse(event.data); } catch { return; }
      if (message && typeof message === "object" && "type" in message && typeof message.type === "string" && "data" in message) onMessage(message as WSMessage);
    };
    socket.onerror = () => onError?.();
    socket.onclose = () => {
      if (disposed) return;
      onState?.("disconnected");
      retry = setTimeout(connect, Math.min(30000, 1000 * 2 ** Math.min(attempts++, 5)));
    };
  };
  connect();
  return { close: () => {
    disposed = true;
    if (retry) clearTimeout(retry);
    if (socket) { socket.onopen = null; socket.onmessage = null; socket.onerror = null; socket.onclose = null; socket.close(); }
  } };
}
