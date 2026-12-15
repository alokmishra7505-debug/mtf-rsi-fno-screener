"""Multi-Timeframe Wilder RSI(14) Screener Engine for NSE F&O Stocks."""

from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from fno_universe import NIFTY_50, NSE_FNO_STOCKS

logging.getLogger("yfinance").setLevel(logging.CRITICAL)

IST = timezone(timedelta(hours=5, minutes=30))


def wilder_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Compute TradingView-compatible Wilder's RSI(14)."""
    clean = series.dropna()
    if len(clean) < period + 2:
        return pd.Series(dtype=float)

    delta = clean.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)

    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # Where avg_loss is 0 and avg_gain > 0, RSI = 100
    rsi = rsi.where(avg_loss != 0.0, 100.0)
    return rsi


def _extract_symbol_df(data: pd.DataFrame, ticker: str, single: bool) -> pd.DataFrame:
    """Extract OHLCV DataFrame for one ticker from yfinance batch download."""
    if single:
        df = data.copy()
    else:
        if ticker not in data.columns.get_level_values(0):
            return pd.DataFrame()
        df = data[ticker].copy()
    df = df.dropna(subset=["Close"])
    return df


def scan_stocks(
    universe: str = "fno",
    custom_symbols: list[str] | None = None,
    monthly_min: float = 60.0,
    weekly_min: float = 60.0,
    daily_min: float = 45.0,
    daily_max: float = 48.0,
    near_pad: float = 4.0,
) -> dict[str, Any]:
    """Run live multi-timeframe RSI(14) scan across selected stock universe."""
    if universe == "nifty50":
        raw_symbols = NIFTY_50
    elif universe == "custom" and custom_symbols:
        raw_symbols = [
            s.strip().upper().replace(".NS", "")
            for s in custom_symbols
            if s.strip()
        ]
    else:
        raw_symbols = NSE_FNO_STOCKS

    tickers = [f"{s}.NS" for s in raw_symbols]
    single = len(tickers) == 1

    data = yf.download(
        tickers=tickers,
        period="5y",
        interval="1d",
        group_by="ticker",
        auto_adjust=True,
        progress=False,
        threads=True,
    )

    results: list[dict[str, Any]] = []
    errors: list[str] = []

    for sym, ticker in zip(raw_symbols, tickers):
        try:
            df = _extract_symbol_df(data, ticker, single)
            if df.empty or len(df) < 250:
                continue

            close_d = df["Close"].astype(float)
            vol_d = df["Volume"].astype(float) if "Volume" in df.columns else pd.Series(0.0, index=df.index)

            # Resample daily -> Weekly (Fri) and Monthly (Month-End)
            close_w = close_d.resample("W-FRI").last().dropna()
            close_m = close_d.resample("ME").last().dropna()

            rsi_d_s = wilder_rsi(close_d, 14)
            rsi_w_s = wilder_rsi(close_w, 14)
            rsi_m_s = wilder_rsi(close_m, 14)

            if rsi_d_s.empty or rsi_w_s.empty or rsi_m_s.empty:
                continue

            d_rsi = float(rsi_d_s.iloc[-1])
            w_rsi = float(rsi_w_s.iloc[-1])
            m_rsi = float(rsi_m_s.iloc[-1])

            if any(np.isnan([d_rsi, w_rsi, m_rsi])):
                continue

            ltp = float(close_d.iloc[-1])
            prev_close = float(close_d.iloc[-2]) if len(close_d) >= 2 else ltp
            chg_pct = ((ltp - prev_close) / prev_close * 100.0) if prev_close else 0.0

            avg_vol_20 = float(vol_d.tail(20).mean()) if len(vol_d) >= 20 else 0.0
            vol_ratio = (float(vol_d.iloc[-1]) / avg_vol_20) if avg_vol_20 > 0 else 0.0

            htf_bullish = (m_rsi >= monthly_min) and (w_rsi >= weekly_min)
            exact_match = htf_bullish and (daily_min <= d_rsi <= daily_max)
            near_match = (
                htf_bullish
                and not exact_match
                and ((daily_min - near_pad) <= d_rsi <= (daily_max + near_pad))
            )

            status = "EXACT" if exact_match else ("NEAR" if near_match else ("HTF_BULL" if htf_bullish else "OTHER"))

            # Distance from center of Daily target zone (e.g. 46.5)
            zone_mid = (daily_min + daily_max) / 2.0
            dist_to_zone = round(abs(d_rsi - zone_mid), 2)

            results.append({
                "symbol": sym,
                "ltp": round(ltp, 2),
                "chg_pct": round(chg_pct, 2),
                "monthly_rsi": round(m_rsi, 2),
                "weekly_rsi": round(w_rsi, 2),
                "daily_rsi": round(d_rsi, 2),
                "vol_ratio": round(vol_ratio, 2),
                "htf_bullish": htf_bullish,
                "exact_match": exact_match,
                "near_match": near_match,
                "status": status,
                "dist_to_zone": dist_to_zone,
                "last_date": df.index[-1].strftime("%Y-%m-%d"),
            })
        except Exception as exc:
            errors.append(f"{sym}: {exc}")

    # Sort: EXACT first, then NEAR, then HTF_BULL, ordered by closeness to daily zone
    priority = {"EXACT": 0, "NEAR": 1, "HTF_BULL": 2, "OTHER": 3}
    results.sort(key=lambda r: (priority[r["status"]], r["dist_to_zone"], -r["monthly_rsi"]))

    exact_list = [r for r in results if r["exact_match"]]
    near_list = [r for r in results if r["near_match"]]
    htf_list = [r for r in results if r["htf_bullish"]]

    return {
        "scanned_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "universe": universe,
        "criteria": {
            "monthly_min": monthly_min,
            "weekly_min": weekly_min,
            "daily_min": daily_min,
            "daily_max": daily_max,
            "near_pad": near_pad,
        },
        "summary": {
            "total_scanned": len(results),
            "exact_count": len(exact_list),
            "near_count": len(near_list),
            "htf_bullish_count": len(htf_list),
            "error_count": len(errors),
        },
        "exact_matches": exact_list,
        "near_matches": near_list,
        "all_stocks": results,
    }
