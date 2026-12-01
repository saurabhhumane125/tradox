# backend/app/feature_engine/indicators/microstructure.py


class MicrostructureAlpha:
    """
    Computes high-frequency L2 Order Book Microstructure indicators:
    - Bid-Ask Spread
    - Order Book Imbalance (OBI)
    - Microprice
    - Order Book Pressure (OBP)
    """

    @staticmethod
    def calculate_l2_metrics(depth: dict) -> dict:
        """
        Calculates L2 metrics for a single snapshot of top 5 bids/asks.
        """
        bids = depth.get("bids", [])
        asks = depth.get("asks", [])

        if not bids or not asks:
            return {
                "bid_ask_spread": 0.0,
                "order_book_imbalance": 0.0,
                "microprice": 0.0,
                "book_pressure_ratio": 1.0,
            }

        # Top levels
        bid_1, bid_vol_1 = (
            float(bids[0].get("price", 0.0)),
            float(bids[0].get("quantity", 0.0)),
        )
        ask_1, ask_vol_1 = (
            float(asks[0].get("price", 0.0)),
            float(asks[0].get("quantity", 0.0)),
        )

        # 1. Spread
        spread = max(0.0, ask_1 - bid_1)

        # 2. Imbalance (Level 1)
        total_vol_1 = bid_vol_1 + ask_vol_1
        obi = (bid_vol_1 - ask_vol_1) / total_vol_1 if total_vol_1 > 0 else 0.0

        # 3. Microprice
        microprice = (
            (bid_1 * ask_vol_1 + ask_1 * bid_vol_1) / total_vol_1
            if total_vol_1 > 0
            else bid_1
        )

        # 4. Book Pressure (Sum of all 5 levels)
        total_bid_vol = sum(float(b.get("quantity", 0.0)) for b in bids[:5])
        total_ask_vol = sum(float(a.get("quantity", 0.0)) for a in asks[:5])
        book_pressure = total_bid_vol / total_ask_vol if total_ask_vol > 0 else 1.0

        return {
            "bid_ask_spread": round(spread, 4),
            "order_book_imbalance": round(obi, 4),
            "microprice": round(microprice, 4),
            "book_pressure_ratio": round(book_pressure, 4),
        }
