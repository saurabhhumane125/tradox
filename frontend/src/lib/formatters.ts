const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const missing = "\u2014";
export const fmt = {
  price: (v?: number | null) => finite(v) ? v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : missing,
  pct: (v?: number | null) => finite(v) ? `${v >= 0 ? "+" : ""}${v.toFixed(2)}%` : missing,
  inr: (v?: number | null) => finite(v) ? `\u20B9${v.toLocaleString("en-IN", { maximumFractionDigits: 0 })}` : missing,
  sentiment: (v?: number | null) => !finite(v) ? "Unavailable" : v > 0.1 ? "Bullish" : v < -0.1 ? "Bearish" : "Neutral",
  signal: (s: string) => s?.toUpperCase() ?? "HOLD",
  time: (s: string) => {
    const date = new Date(s);
    return Number.isNaN(date.getTime()) ? missing : date.toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" });
  },
};
