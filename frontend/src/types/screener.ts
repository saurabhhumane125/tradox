export interface ScreenerItem {
  symbol: string;
  timeframe: string;
  signal: "BUY" | "SELL" | "HOLD";
  confidence: number;
  current_price: number;
  target_price: number;
  stop_loss?: number;
  risk_reward: number;
  risk_level: string;
  predicted_at?: string;
  created_at?: string;
}

export interface ScreenerResponse {
  timeframe: string;
  signal: string;
  count: number;
  results: ScreenerItem[];
}
