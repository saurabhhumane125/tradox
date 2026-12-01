import { create } from "zustand";

interface AgentStore {
  enabled: boolean;
  mode: "paper" | "semi-auto" | "full-auto";
  dailyPnl: number;
  tradesToday: number;
  logs: string[];
  setEnabled: (v: boolean) => void;
  setMode: (m: "paper" | "semi-auto" | "full-auto") => void;
  addLog: (log: string) => void;
  setDailyPnl: (v: number) => void;
}

export const useAgentStore = create<AgentStore>((set) => ({
  enabled: false,
  mode: "paper",
  dailyPnl: 0,
  tradesToday: 0,
  logs: [],
  setEnabled: (enabled) => set({ enabled }),
  setMode: (mode) => set({ mode }),
  addLog: (log) =>
    set((s) => ({ logs: [log, ...s.logs].slice(0, 100) })),
  setDailyPnl: (dailyPnl) => set({ dailyPnl }),
}));