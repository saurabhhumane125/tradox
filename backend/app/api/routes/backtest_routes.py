from fastapi import APIRouter, HTTPException

from app.backtest_engine.runner import BacktestRunner

router = APIRouter()


@router.get("/run/{symbol}")
async def run_backtest(symbol: str, timeframe: str = "day"):
    runner = BacktestRunner()
    result = await runner.run(symbol, timeframe)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result
