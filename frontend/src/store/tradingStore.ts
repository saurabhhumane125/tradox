import { create } from "zustand";
import { Prediction } from "@/types/prediction";
import { Stock } from "@/types/stock";
import type { ConnectionState } from "@/lib/websocket";

export interface Quote {
  price: number;
  previous: number;
  sourceTimestamp?: string;
  receivedAt: number;
  changedAt: number;
}

interface TradingStore {
  universe: Stock[];
  predictions: Record<string, Prediction>;
  selectedSymbol: string;
  selectedTimeframe: string;
  livePrices: Record<string, number>;
  quotes: Record<string, Quote>;
  streamState: ConnectionState;
  lastFrameAt: number;
  frameSymbolCount: number;
  applyTicks: (ticks: Record<string, unknown>) => void;
  setStreamState: (state: ConnectionState) => void;
  setUniverse: (stocks: Stock[]) => void;
  setPrediction: (symbol: string, pred: Prediction) => void;
  setSelectedSymbol: (s: string) => void;
  setSelectedTimeframe: (tf: string) => void;
  setLivePrice: (symbol: string, price: number) => void;
}

export const useTradingStore = create<TradingStore>((set) => ({
  universe: [],
  predictions: {},
  selectedSymbol: "RELIANCE",
  selectedTimeframe: "day",
  livePrices: {},
  quotes: {},
  streamState: "connecting",
  lastFrameAt: 0,
  frameSymbolCount: 0,
  setStreamState: (streamState) => set({ streamState }),
  applyTicks: (ticks) => set(state => {
    const now = Date.now();
    const quotes = { ...state.quotes };
    const livePrices = { ...state.livePrices };
    let valid = 0;
    for (const [symbol, value] of Object.entries(ticks)) {
      if (!value || typeof value !== "object" || !("price" in value)) continue;
      const price = value.price;
      if (typeof price !== "number" || !Number.isFinite(price) || price <= 0) continue;
      const timestamp = "ts" in value && typeof value.ts === "string" ? value.ts : undefined;
      const previous = quotes[symbol];
      // Never replace a newer source observation with an older one.
      if (timestamp && previous?.sourceTimestamp && Date.parse(timestamp) < Date.parse(previous.sourceTimestamp)) continue;
      const changed = previous?.price !== price;
      quotes[symbol] = { price, previous: previous?.price ?? price, sourceTimestamp: timestamp, receivedAt: now, changedAt: changed ? now : previous.changedAt };
      livePrices[symbol] = price;
      valid++;
    }
    return { quotes, livePrices, lastFrameAt: now, frameSymbolCount: valid };
  }),
  setUniverse: (stocks) => set({ universe: stocks }),
  setPrediction: (symbol, pred) =>
    set((s) => ({
      predictions: { ...s.predictions, [symbol]: pred },
    })),
  setSelectedSymbol: (selectedSymbol) => set({ selectedSymbol }),
  setSelectedTimeframe: (selectedTimeframe) =>
    set({ selectedTimeframe }),
  setLivePrice: (symbol, price) =>
    set((s) => ({
      livePrices: { ...s.livePrices, [symbol]: price },
    })),
}));
