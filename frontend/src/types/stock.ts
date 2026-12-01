export interface Stock {
  symbol: string;
  name: string;
  sector: string;
  market_cap: string;
}

export interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}