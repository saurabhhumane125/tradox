import type { TradeRequest } from "@/types/trade";

export interface ManualTicket {
  symbol: string;
  side: "BUY" | "SELL";
  quantity: string;
  orderType: "market" | "limit";
  price: string;
  stop: string;
  target: string;
}

export function buildManualOrder(ticket: ManualTicket, symbols: string[], reference?: number, ownedQuantity?: number): TradeRequest & { skip_market_hours: boolean } {
  const symbol = ticket.symbol.trim().toUpperCase();
  if (!symbols.includes(symbol)) throw new Error("Choose a symbol from the stock universe.");
  if (!/^\d+$/.test(ticket.quantity.trim()) || !Number.isSafeInteger(Number(ticket.quantity)) || Number(ticket.quantity) <= 0) throw new Error("Quantity must be a positive whole number.");
  const positive = (value: string, label: string) => {
    const number = Number(value);
    if (!value.trim() || !Number.isFinite(number) || number <= 0) throw new Error(`${label} must be a positive price.`);
    return number;
  };
  const order: TradeRequest & { skip_market_hours: boolean } = { symbol, side: ticket.side, quantity: Number(ticket.quantity), order_type: ticket.orderType, skip_market_hours: true };
  if (ticket.orderType === "limit") order.price = positive(ticket.price, "Limit price");
  if (ticket.side === "SELL") {
    if (ownedQuantity === undefined || order.quantity > ownedQuantity) throw new Error("Sell quantity exceeds your manual holding. Short selling is unavailable.");
    return order;
  }
  if (ticket.stop.trim()) order.stop_loss = positive(ticket.stop, "Stop loss");
  if (ticket.target.trim()) order.target_price = positive(ticket.target, "Target");
  const entry = order.price ?? reference;
  if (typeof entry === "number" && Number.isFinite(entry) && entry > 0) {
    if (order.stop_loss !== undefined && order.stop_loss >= entry) throw new Error("Buy stop must be below the reference entry price.");
    if (order.target_price !== undefined && order.target_price <= entry) throw new Error("Buy target must be above the reference entry price.");
  }
  if (order.stop_loss !== undefined && order.target_price !== undefined && order.stop_loss >= order.target_price) throw new Error("Target must be above stop loss.");
  return order;
}
