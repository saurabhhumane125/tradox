"use client";
import { useWebSocket } from "@/hooks/useWebSocket";
import { useTradingStore } from "@/store/tradingStore";
export default function MarketStream() {
  const applyTicks = useTradingStore(s => s.applyTicks);
  const setStreamState = useTradingStore(s => s.setStreamState);
  useWebSocket("/ws/prices", message => {
    if (message.type === "price_update" && message.data && typeof message.data === "object" && !Array.isArray(message.data)) applyTicks(message.data as Record<string, unknown>);
  }, true, setStreamState);
  return null;
}
