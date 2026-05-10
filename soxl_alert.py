"""
SOXL Top 10 Holdings — 52-Week High Drop Alert
Sends an email when any holding drops 10% or 15% below its 52-week high.
"""

import yfinance as yf
import smtplib
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime

# ── Holdings ────────────────────────────────────────────────────────────────
HOLDINGS = [
    {"ticker": "MU",   "name": "Micron Technology",        "weight": 9.89},
    {"ticker": "AVGO", "name": "Broadcom Inc.",             "weight": 8.52},
    {"ticker": "AMD",  "name": "Advanced Micro Devices",   "weight": 8.43},
    {"ticker": "INTC", "name": "Intel Corporation",        "weight": 7.55},
    {"ticker": "NVDA", "name": "NVIDIA Corporation",       "weight": 7.07},
    {"ticker": "MRVL", "name": "Marvell Technology",       "weight": 6.58},
    {"ticker": "AMAT", "name": "Applied Materials",        "weight": 5.24},
    {"ticker": "MPWR", "name": "Monolithic Power Systems", "weight": 4.44},
    {"ticker": "LRCX", "name": "Lam Research",             "weight": 4.20},
    {"ticker": "KLAC", "name": "KLA Corporation",          "weight": 3.90},
]

ALERT_THRESHOLD_WARN   = 10.0   # % — yellow watch
ALERT_THRESHOLD_DANGER = 15.0   # % — red alert

# ── Config (from GitHub Secrets / environment variables) ────────────────────
GMAIL_USER     = os.environ["GMAIL_USER"]      # your Gmail address
GMAIL_PASSWORD = os.environ["GMAIL_PASSWORD"]  # Gmail App Password
ALERT_EMAIL_TO = os.environ["ALERT_EMAIL_TO"]  # destination address


def fetch_stock_data(ticker: str) -> dict:
    """Return current price, 52-week high, and drop % for a ticker."""
    stock = yf.Ticker(ticker)
    hist  = stock.history(period="1y")
    if hist.empty:
        raise ValueError(f"No data returned for {ticker}")
    high_52w     = hist["High"].max()
    current      = hist["Close"].iloc[-1]
    drop_pct     = (high_52w - current) / high_52w * 100
    return {
        "ticker":    ticker,
        "current":   round(current, 2),
        "high_52w":  round(high_52w, 2),
        "drop_pct":  round(drop_pct, 2),
    }


def build_email_html(results: list) -> tuple[str, str]:
    """Return (subject, html_body) for the alert email."""
    alerts_danger = [r for r in results if r["drop_pct"] >= ALERT_THRESHOLD_DANGER]
    alerts_warn   = [r for r in results if ALERT_THRESHOLD_WARN <= r["drop_pct"] < ALERT_THRESHOLD_DANGER]
    safe          = [r for r in results if r["drop_pct"] < ALERT_THRESHOLD_WARN]

    total_alerts  = len(alerts_danger) + len(alerts_warn)
    date_str      = datetime.now().strftime("%b %d, %Y")

    if total_alerts == 0:
        subject = f"✅ SOXL Alert — All clear ({date_str})"
    elif alerts_danger:
        subject = f"🔴 SOXL Alert — {len(alerts_danger)} stock(s) down 15%+ from 52-week high ({date_str})"
    else:
        subject = f"🟡 SOXL Alert — {len(alerts_warn)} stock(s) down 10%+ from 52-week high ({date_str})"

    def row_color(drop):
        if drop >= 15: return "#fff5f5"
        if drop >= 10: return "#fffbea"
        return "#f0faf4"

    def badge(drop):
        if drop >= 15: return '<span style="background:#fee2e2;color:#991b1b;padding:2px 8px;border-radius:4px;font-size:12px;">🔴 15%+ Drop</span>'
        if drop >= 10: return '<span style="background:#fef3c7;color:#92400e;padding:2px 8px;border-radius:4px;font-size:12px;">🟡 10%+ Drop</span>'
        return '<span style="background:#d1fae5;color:#065f46;padding:2px 8px;border-radius:4px;font-size:12px;">✅ OK</span>'

    rows = ""
    for r in results:
        h = next(x for x in HOLDINGS if x["ticker"] == r["ticker"])
        bar_pct = min(r["drop_pct"] / 30 * 100, 100)
        bar_color = "#ef4444" if r["drop_pct"] >= 15 else "#f59e0b" if r["drop_pct"] >= 10 else "#10b981"
        rows += f"""
        <tr style="background:{row_color(r['drop_pct'])}; border-bottom:1px solid #e5e7eb;">
          <td style="padding:12px 16px; font-weight:600;">{r['ticker']}</td>
          <td style="padding:12px 8px; color:#4b5563; font-size:13px;">{h['name']}</td>
          <td style="padding:12px 8px; text-align:right;">${r['current']}</td>
          <td style="padding:12px 8px; text-align:right;">${r['high_52w']}</td>
          <td style="padding:12px 8px; text-align:center;">
            <div style="background:#e5e7eb;border-radius:99px;height:6px;width:80px;display:inline-block;vertical-align:middle;">
              <div style="background:{bar_color};width:{bar_pct:.1f}%;height:6px;border-radius:99px;"></div>
            </div>
            <span style="margin-left:6px;font-weight:600;">{r['drop_pct']}%</span>
          </td>
          <td style="padding:12px 16px; text-align:center;">{badge(r['drop_pct'])}</td>
        </tr>"""

    html = f"""
    <!DOCTYPE html>
    <html>
    <body style="margin:0;padding:0;font-family:Arial,sans-serif;background:#f3f4f6;">
      <div style="max-width:680px;margin:32px auto;background:#fff;border-radius:12px;overflow:hidden;border:1px solid #e5e7eb;">

        <div style="background:#1e1b4b;padding:24px 28px;">
          <h1 style="margin:0;color:#fff;font-size:20px;">SOXL Holdings Alert</h1>
          <p style="margin:6px 0 0;color:#a5b4fc;font-size:13px;">{date_str} · Top 10 holdings vs 52-week high</p>
        </div>

        <div style="display:flex;gap:12px;padding:20px 28px;background:#f8fafc;border-bottom:1px solid #e5e7eb;">
          <div style="flex:1;background:#fff;border-radius:8px;padding:12px 16px;border:1px solid #e5e7eb;text-align:center;">
            <div style="font-size:11px;color:#6b7280;text-transform:uppercase;letter-spacing:.5px;">🔴 15%+ Alert</div>
            <div style="font-size:28px;font-weight:700;color:#dc2626;">{len(alerts_danger)}</div>
          </div>
          <div style="flex:1;background:#fff;border-radius:8px;padding:12px 16px;border:1px solid #e5e7eb;text-align:center;">
            <div style="font-size:11px;color:#6b7280;text-transform:uppercase;letter-spacing:.5px;">🟡 10%+ Watch</div>
            <div style="font-size:28px;font-weight:700;color:#d97706;">{len(alerts_warn)}</div>
          </div>
          <div style="flex:1;background:#fff;border-radius:8px;padding:12px 16px;border:1px solid #e5e7eb;text-align:center;">
            <div style="font-size:11px;color:#6b7280;text-transform:uppercase;letter-spacing:.5px;">✅ All clear</div>
            <div style="font-size:28px;font-weight:700;color:#059669;">{len(safe)}</div>
          </div>
        </div>

        <table style="width:100%;border-collapse:collapse;">
          <thead>
            <tr style="background:#f9fafb;border-bottom:2px solid #e5e7eb;">
              <th style="padding:10px 16px;text-align:left;font-size:12px;color:#6b7280;font-weight:600;">TICKER</th>
              <th style="padding:10px 8px;text-align:left;font-size:12px;color:#6b7280;font-weight:600;">NAME</th>
              <th style="padding:10px 8px;text-align:right;font-size:12px;color:#6b7280;font-weight:600;">PRICE</th>
              <th style="padding:10px 8px;text-align:right;font-size:12px;color:#6b7280;font-weight:600;">52W HIGH</th>
              <th style="padding:10px 8px;text-align:center;font-size:12px;color:#6b7280;font-weight:600;">DROP</th>
              <th style="padding:10px 16px;text-align:center;font-size:12px;color:#6b7280;font-weight:600;">STATUS</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>

        <div style="padding:16px 28px;background:#f8fafc;border-top:1px solid #e5e7eb;font-size:11px;color:#9ca3af;">
          Data via Yahoo Finance · Prices delayed ~15 min · Run by GitHub Actions
        </div>
      </div>
    </body>
    </html>"""

    return subject, html


def send_email(subject: str, html_body: str):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = GMAIL_USER
    msg["To"]      = ALERT_EMAIL_TO
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(GMAIL_USER, GMAIL_PASSWORD)
        server.sendmail(GMAIL_USER, ALERT_EMAIL_TO, msg.as_string())

    print(f"Email sent → {ALERT_EMAIL_TO}")


def main():
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Fetching stock data…")
    results = []
    errors  = []

    for h in HOLDINGS:
        try:
            data = fetch_stock_data(h["ticker"])
            results.append(data)
            status = "🔴" if data["drop_pct"] >= 15 else "🟡" if data["drop_pct"] >= 10 else "✅"
            print(f"  {status} {h['ticker']:5s}  current=${data['current']:8.2f}  52w_high=${data['high_52w']:8.2f}  drop={data['drop_pct']:5.1f}%")
        except Exception as e:
            print(f"  ❌ {h['ticker']}: {e}")
            errors.append(h["ticker"])

    if not results:
        print("No data fetched — aborting.")
        return

    subject, html = build_email_html(results)
    send_email(subject, html)

    if errors:
        print(f"Skipped tickers (errors): {', '.join(errors)}")


if __name__ == "__main__":
    main()
