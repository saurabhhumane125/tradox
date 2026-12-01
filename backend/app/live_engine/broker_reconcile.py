from app.live_engine.storage import live_storage
from app.paper_engine.portfolio import portfolio_manager


class BrokerReconciler:
    """Compares broker positions vs local paper mirror for the 'live' ledger."""

    def diff(self) -> dict:
        conn = live_storage.get_conn()
        broker = conn.execute(
            "SELECT symbol, qty, avg_price FROM live_positions WHERE ledger='live'"
        ).fetchall()
        conn.close()

        broker_map = {r["symbol"]: dict(r) for r in broker}
        local_positions = (
            portfolio_manager.get_positions("live") if "live" in ("live",) else []
        )
        local_map = {p["symbol"]: p for p in local_positions}

        only_broker = [s for s in broker_map if s not in local_map]
        only_local = [s for s in local_map if s not in broker_map]
        mismatched = []
        for s in set(broker_map) & set(local_map):
            if int(broker_map[s]["qty"]) != int(local_map[s]["qty"]):
                mismatched.append(
                    {
                        "symbol": s,
                        "broker_qty": broker_map[s]["qty"],
                        "local_qty": local_map[s]["qty"],
                    }
                )

        return {
            "only_broker": only_broker,
            "only_local": only_local,
            "mismatched": mismatched,
            "healthy": not (only_broker or only_local or mismatched),
        }


broker_reconciler = BrokerReconciler()
