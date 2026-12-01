export interface TradeRequest {
  symbol: string;
  side: "BUY" | "SELL";
  quantity: number;
  price?: number;
  stop_loss?: number;
  target_price?: number;
  order_type: "market" | "limit";
}

export interface Position {
  symbol: string;
  qty: number;
  entry_price: number;
  current_price: number;
  unrealized_pnl: number;
  entry_time: string;
}

export interface Portfolio {
  cash: number;
  equity: number;
  positions: Position[];
  unrealized_pnl: number;
  realized_pnl: number;
}