"""Generate static auto-updating dashboard data, self-contained HTML report, and WhatsApp digest."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from screener import scan_stocks

BASE_DIR = Path(__file__).resolve().parent
DOCS_DIR = BASE_DIR / "docs"
DATA_DIR = DOCS_DIR / "data"


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    result = scan_stocks(
        universe="fno",
        monthly_min=60.0,
        weekly_min=60.0,
        daily_min=45.0,
        daily_max=48.0,
        near_pad=4.0,
    )

    # 1. Write JSON for GitHub Pages dashboard
    json_path = DATA_DIR / "latest.json"
    json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    # 2. Write CSV
    csv_path = DATA_DIR / "latest.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Symbol", "LTP", "1D Chg %", "Monthly RSI", "Weekly RSI", "Daily RSI", "Vol Ratio", "Status", "Last Date"])
        for r in result["all_stocks"]:
            writer.writerow([
                r["symbol"], r["ltp"], r["chg_pct"],
                r["monthly_rsi"], r["weekly_rsi"], r["daily_rsi"],
                r["vol_ratio"], r["status"], r["last_date"],
            ])

    # 3. Write self-contained shareable HTML (works offline on WhatsApp/Email)
    index_template = (DOCS_DIR / "index.html").read_text(encoding="utf-8")
    embedded = index_template.replace(
        "/* __EMBEDDED_DATA__ */",
        f"window.__PRELOADED_SCAN__ = {json.dumps(result)};",
    )
    (DOCS_DIR / "share_report.html").write_text(embedded, encoding="utf-8")

    # 4. Write WhatsApp / Telegram text digest
    s = result["summary"]
    lines = [
        f"*MTF RSI F&O Screener* ({result['scanned_at']})",
        "Strategy: Monthly > 60 | Weekly > 60 | Daily 45–48",
        f"Scanned: {s['total_scanned']} | Exact: {s['exact_count']} | Near: {s['near_count']} | HTF Bull: {s['htf_bullish_count']}",
        "",
    ]
    if result["exact_matches"]:
        lines.append("*EXACT MATCHES (D 45–48):*")
        for r in result["exact_matches"]:
            lines.append(f"• {r['symbol']} ₹{r['ltp']} | M:{r['monthly_rsi']} W:{r['weekly_rsi']} D:{r['daily_rsi']}")
    else:
        lines.append("*EXACT MATCHES:* None today")

    if result["near_matches"]:
        lines.append("")
        lines.append("*NEAR ZONE (D 41–52):*")
        for r in result["near_matches"][:10]:
            lines.append(f"• {r['symbol']} ₹{r['ltp']} | M:{r['monthly_rsi']} W:{r['weekly_rsi']} D:{r['daily_rsi']}")

    (DATA_DIR / "whatsapp_summary.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated static outputs in {DOCS_DIR}: Exact={s['exact_count']}, Near={s['near_count']}, Total={s['total_scanned']}")


if __name__ == "__main__":
    main()
