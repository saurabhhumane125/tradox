export interface PredictionDirection {
  up: number;
  sideways: number;
  down: number;
}

export interface Prediction {
  model_version?: string;
  feature_as_of?: string;
  confidence_kind?: string;
  symbol?: string;
  timeframe?: string;
  signal: "BUY" | "SELL" | "HOLD" | string;
  confidence?: number;
  risk_level?: string;
  direction: PredictionDirection;
  current_price?: number;
  model_price?: number;
  display_price?: number;
  price_source?: string;
  target_price?: number;
  target1?: number;
  target2?: number;
  target_bullish?: number;
  target_bearish?: number;
  stop_loss?: number;
  risk_reward?: number;
  entry_zone?: [number, number] | number[];
  position_size_inr?: number;
  quantity?: number;
  model_agreement?: string;
  regime?: string;
  predicted_return_pct?: number;
  news_sentiment?: number;
  entry_window?: string;
  predicted_at?: string;
  [key: string]: unknown;
}

export interface SwingForecastItem {
  horizon_days: number;
  direction: string;
  target_price: number;
  expected_return_pct: number;
  confidence_pct: number;
}

export interface SwingForecastResponse {
  quality?: {
    status: string;
    feature_as_of: string | null;
    confidence_kind: string;
    reasons: string[];
  };
  symbol: string;
  current_price?: number;
  models_fused?: string[];
  forecasts: Record<string, SwingForecastItem>;
}
