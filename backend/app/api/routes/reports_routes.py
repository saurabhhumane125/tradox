from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.reports.tax_calculator import tax_calculator
from app.reports.weekly_report import weekly_report

router = APIRouter()


@router.get("/tax/{portfolio}")
async def tax_summary(portfolio: str):
    return tax_calculator.calculate(portfolio.lower())


@router.post("/weekly/generate")
async def weekly_generate():
    return weekly_report.generate()


@router.get("/weekly/latest")
async def weekly_latest():
    files = sorted(Path(weekly_report.out_dir).glob("weekly_*.html"), reverse=True)
    if not files:
        raise HTTPException(404, "No report")
    return FileResponse(str(files[0]), media_type="text/html", filename=files[0].name)


@router.post("/weekly/email")
async def weekly_email():
    return weekly_report.email_last()
