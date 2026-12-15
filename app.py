"""FastAPI server for the Multi-Timeframe RSI F&O Stock Screener & Dashboard."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from screener import scan_stocks

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="MTF RSI Futures & Stocks Screener", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_LAST_SCAN: dict[str, Any] | None = None


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/scan")
def api_scan(
    universe: str = Query("fno", description="fno | nifty50 | custom"),
    custom: str = Query("", description="Comma-separated NSE symbols"),
    monthly_min: float = Query(60.0, ge=0, le=100),
    weekly_min: float = Query(60.0, ge=0, le=100),
    daily_min: float = Query(45.0, ge=0, le=100),
    daily_max: float = Query(48.0, ge=0, le=100),
    near_pad: float = Query(4.0, ge=0, le=20),
) -> dict[str, Any]:
    global _LAST_SCAN
    custom_list = [s.strip() for s in custom.split(",") if s.strip()] if custom else None
    result = scan_stocks(
        universe=universe,
        custom_symbols=custom_list,
        monthly_min=monthly_min,
        weekly_min=weekly_min,
        daily_min=daily_min,
        daily_max=daily_max,
        near_pad=near_pad,
    )
    _LAST_SCAN = result
    return result


@app.get("/api/export")
def api_export(tab: str = Query("exact", description="exact | near | all")) -> StreamingResponse:
    data = _LAST_SCAN or {"exact_matches": [], "near_matches": [], "all_stocks": []}
    if tab == "near":
        rows = data.get("near_matches", [])
    elif tab == "all":
        rows = data.get("all_stocks", [])
    else:
        rows = data.get("exact_matches", [])

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Symbol", "LTP", "1D Chg %", "Monthly RSI", "Weekly RSI", "Daily RSI", "Vol Ratio", "Status", "Last Date"])
    for r in rows:
        writer.writerow([
            r["symbol"], r["ltp"], r["chg_pct"],
            r["monthly_rsi"], r["weekly_rsi"], r["daily_rsi"],
            r["vol_ratio"], r["status"], r["last_date"],
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=mtf_rsi_{tab}.csv"},
    )
