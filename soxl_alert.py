"""
SOXL Top 10 Holdings — 52-Week High Drop Alert
Sends an email when any holding drops 10% or 15% below its 52-week high,
with volume spike detection and 200-day moving average trend context.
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

ALERT_THRESHOLD_WARN    = 10.0  # % — yellow watch
ALERT_THRESHOLD_DANGER  = 15.0  # % — red alert
VOLUME_SPIKE_MULTIPLIER = 1.5   # flag if today's volume > 1.5x 20-day avg
MA_PERIOD = 200                 # days for moving average trend

# ── Config (from GitHub Secrets / environment variables) ────────────────────
GMAIL_USER     = os.environ["GMAIL_USER"]
GMAIL_PASSWORD = os.environ["GMAIL_PASSWORD"]
ALERT_EMAIL_TO = os.environ["ALERT_EMAIL_TO"]


def fetch_stock_data(ticker: str) -> dict:
    """Return price, 52w high, drop %, volume analysis, and 200-day MA for a ticker."""
    stock = yf.Ticker(ticker)
    hist  = stock.history(period="18mo")
    if hist.empty or len(hist) < MA_PERIOD:
        raise ValueError(f"Insufficient data for {ticker}")

    high_52w = hist["High"].iloc[-252:].max()
    current  = hist["Close"].iloc[-1]
    drop_pct = (high_52w - current) / high_52w * 100

    # 200-day MA
    ma_200       = hist["Close"].rolling(MA_PERIOD).mean().iloc[-1]
    above_ma_200 = current > ma_200
    pct_from_ma  = (current - ma_200) / ma_200 * 100

    # Volume: compare today vs 20-day average
    vol_today   = hist["Volume"].iloc[-1]
    vol_20d_avg = hist["Volume"].iloc[-21:-1].mean()
    vol_ratio   = vol_today / vol_20d_avg if vol_20d_avg > 0 else 1.0
    vol_spike   = vol_ratio >= VOLUME_SPIKE_MULTIPLIER

    # 5-day price trend
    price_5d_ago = hist["Close"].iloc[-6]
    trend_5d_pct = (current - price_5d_ago) / price_5d_ago * 100

    return {
        "ticker":       ticker,
        "current":      round(current, 2),
        "high_52w":     round(high_52w, 2),
        "drop_pct":     round(drop_pct, 2),
        "ma_200":       round(ma_200, 2),
        "above_ma_200": above_ma_200,
        "pct_from_ma":  round(pct_from_ma, 2),
        "vol_today":    int(vol_today),
        "vol_20d_avg":  int(vol_20d_avg),
        "vol_ratio":    round(vol_ratio, 2),
        "vol_spike":    vol_spike,
        "trend_5d_pct": round(trend_5d_pct, 2),
    }


def buy_signal_score(r: dict) -> tuple[str, str]:
    """
    Score based on three factors:
      - Drop in alert zone (10%+)
      - Price above 200-day MA (healthy long-term trend)
      - Volume NOT spiking on the drop (quiet pullback = healthier)
    Returns (signal_label, signal_color_hex)
    """
    score = 0
    if r["drop_pct"] >= ALERT_THRESHOLD_WARN:
        score += 1
    if r["above_ma_200"]:
        score += 1
    if not r["vol_spike"]:
        score += 1

    if score == 3:
        return "Strong setup", "#059669"
    elif score == 2:
        return "Moderate setup", "#d97706"
    else:
        return "Weak setup", "#dc2626"


def vol_label(r: dict) -> str:
    if r["vol_spike"]:
        return f'<span style="color:#dc2626;font-weight:600;">⚠ {r["vol_ratio"]:.1f}x avg (spike)</span>'
    return f'<span style="color:#6b7280;">{r["vol_ratio"]:.1f}x avg (normal)</span>'


def ma_label(r: dict) -> str:
    arrow     = "▲" if r["above_ma_200"] else "▼"
    color     = "#059669" if r["above_ma_200"] else "#dc2626"
    direction = "above" if r["above_ma_200"] else "below"
    return f'<span style="color:{color};font-weight:600;">{arrow} {abs(r["pct_from_ma"]):.1f}% {direction} 200-MA</span>'


def build_email_html(results: list) -> tuple[str, str]:
    alerts_danger = [r for r in results if r["drop_pct"] >= ALERT_THRESHOLD_DANGER]
    alerts_warn   = [r for r in results if ALERT_THRESHOLD_WARN <= r["drop_pct"] < ALERT_THRESHOLD_DANGER]
    safe          = [r for r in results if r["drop_pct"] < ALERT_THRESHOLD_WARN]
    total_alerts  = len(alerts_danger) + len(alerts_warn)
    date_str      = datetime.now().strftime("%b %d, %Y")

    strong = [r for r in results if buy_signal_score(r)[0] == "Strong setup" and r["drop_pct"] >= ALERT_THRESHOLD_WARN]

    if total_alerts == 0:
        subject = f"✅ SOXL Alert — All clear ({date_str})"
    elif strong:
        subject = f"🟢 SOXL Alert — {len(strong)} strong buy setup(s) detected ({date_str})"
    elif alerts_danger:
        subject = f"🔴 SOXL Alert — {len(alerts_danger)} stock(s) down 15%+ from 52-week high ({date_str})"
    else:
        subject = f"🟡 SOXL Alert — {len(alerts_warn)} stock(s) down 10%+ from 52-week high ({date_str})"

    def row_bg(drop):
        if drop >= 15: return "#fff5f5"
        if drop >= 10: return "#fffbea"
        return "#ffffff"

    def drop_badge(drop):
        if drop >= 15:
            return '<span style="background:#fee2e2;color:#991b1b;padding:2px 8px;border-radius:4px;font-size:11px;">🔴 15%+ drop</span>'
        if drop >= 10:
            return '<span style="background:#fef3c7;color:#92400e;padding:2px 8px;border-radius:4px;font-size:11px;">🟡 10%+ drop</span>'
        return '<span style="background:#d1fae5;color:#065f46;padding:2px 8px;border-radius:4px;font-size:11px;">✅ OK</span>'

    rows = ""
    for r in results:
        h             = next(x for x in HOLDINGS if x["ticker"] == r["ticker"])
        bar_pct       = min(r["drop_pct"] / 30 * 100, 100)
        bar_color     = "#ef4444" if r["drop_pct"] >= 15 else "#f59e0b" if r["drop_pct"] >= 10 else "#10b981"
        signal_label, signal_color = buy_signal_score(r)
        trend_arrow   = "▲" if r["trend_5d_pct"] >= 0 else "▼"
        trend_color   = "#059669" if r["trend_5d_pct"] >= 0 else "#dc2626"

        rows += f"""
        <tr style="background:{row_bg(r['drop_pct'])};border-bottom:1px solid #e5e7eb;">
          <td style="padding:14px 16px;">
            <div style="font-weight:700;font-size:14px;">{r['ticker']}</div>
            <div style="font-size:11px;color:#6b7280;">{h['name']}</div>
            <div style="font-size:11px;color:#6b7280;">{h['weight']}% of ETF</div>
          </td>
          <td style="padding:14px 8px;text-align:right;">
            <div style="font-weight:600;">${r['current']}</div>
            <div style="font-size:11px;color:{trend_color};">{trend_arrow} {abs(r['trend_5d_pct']):.1f}% (5d)</div>
          </td>
          <td style="padding:14px 8px;text-align:center;">
            <div style="background:#e5e7eb;border-radius:99px;height:6px;width:80px;display:inline-block;vertical-align:middle;">
              <div style="background:{bar_color};width:{bar_pct:.1f}%;height:6px;border-radius:99px;"></div>
            </div>
            <div style="font-weight:700;margin-top:4px;">{r['drop_pct']}%</div>
            {drop_badge(r['drop_pct'])}
          </td>
          <td style="padding:14px 8px;font-size:12px;">
            {ma_label(r)}<br>
            <span style="color:#9ca3af;font-size:11px;">200-MA: ${r['ma_200']}</span>
          </td>
          <td style="padding:14px 8px;font-size:12px;">
            {vol_label(r)}<br>
            <span style="color:#9ca3af;font-size:11px;">Avg: {r['vol_20d_avg']:,}</span>
          </td>
          <td style="padding:14px 16px;text-align:center;">
            <span style="background:{signal_color}1a;color:{signal_color};padding:4px 10px;border-radius:6px;font-size:12px;font-weight:600;">{signal_label}</span>
          </td>
        </tr>"""

    legend = """
    <tr style="background:#f8fafc;">
      <td colspan="6" style="padding:12px 16px;font-size:11px;color:#6b7280;">
        <strong>Buy signal scoring:</strong>
        &nbsp;🟢 <strong>Strong setup</strong> = drop in alert zone + price above 200-day MA + no volume spike &nbsp;|&nbsp;
        🟡 <strong>Moderate</strong> = 2 of 3 conditions &nbsp;|&nbsp;
        🔴 <strong>Weak</strong> = 1 or fewer conditions met.<br>
        A volume spike (1.5x+ 20-day avg) on a down day suggests institutional selling — caution.
        Price above 200-day MA suggests the long-term trend remains intact.
      </td>
    </tr>"""

    html = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;font-family:Arial,sans-serif;background:#f3f4f6;">
  <div style="max-width:780px;margin:32px auto;background:#fff;border-radius:12px;overflow:hidden;border:1px solid #e5e7eb;">

    <div style="background:#1e1b4b;padding:24px 28px;">
      <h1 style="margin:0;color:#fff;font-size:20px;">SOXL Holdings Alert</h1>
      <p style="margin:6px 0 0;color:#a5b4fc;font-size:13px;">{date_str} · Drop from 52-week high · Volume · 200-day MA trend</p>
    </div>

    <div style="display:flex;gap:12px;padding:20px 28px;background:#f8fafc;border-bottom:1px solid #e5e7eb;flex-wrap:wrap;">
      <div style="flex:1;min-width:100px;background:#fff;border-radius:8px;padding:12px 16px;border:1px solid #e5e7eb;text-align:center;">
        <div style="font-size:11px;color:#6b7280;text-transform:uppercase;letter-spacing:.5px;">🔴 15%+ alert</div>
        <div style="font-size:28px;font-weight:700;color:#dc2626;">{len(alerts_danger)}</div>
      </div>
      <div style="flex:1;min-width:100px;background:#fff;border-radius:8px;padding:12px 16px;border:1px solid #e5e7eb;text-align:center;">
        <div style="font-size:11px;color:#6b7280;text-transform:uppercase;letter-spacing:.5px;">🟡 10%+ watch</div>
        <div style="font-size:28px;font-weight:700;color:#d97706;">{len(alerts_warn)}</div>
      </div>
      <div style="flex:1;min-width:100px;background:#fff;border-radius:8px;padding:12px 16px;border:1px solid #e5e7eb;text-align:center;">
        <div style="font-size:11px;color:#6b7280;text-transform:uppercase;letter-spacing:.5px;">✅ All clear</div>
        <div style="font-size:28px;font-weight:700;color:#059669;">{len(safe)}</div>
      </div>
      <div style="flex:1;min-width:100px;background:#fff;border-radius:8px;padding:12px 16px;border:1px solid #e5e7eb;text-align:center;">
        <div style="font-size:11px;color:#6b7280;text-transform:uppercase;letter-spacing:.5px;">🟢 Strong setups</div>
        <div style="font-size:28px;font-weight:700;color:#059669;">{len(strong)}</div>
      </div>
    </div>

    <table style="width:100%;border-collapse:collapse;">
      <thead>
        <tr style="background:#f9fafb;border-bottom:2px solid #e5e7eb;">
          <th style="padding:10px 16px;text-align:left;font-size:11px;color:#6b7280;font-weight:600;">STOCK</th>
          <th style="padding:10px 8px;text-align:right;font-size:11px;color:#6b7280;font-weight:600;">PRICE</th>
          <th style="padding:10px 8px;text-align:center;font-size:11px;color:#6b7280;font-weight:600;">DROP FROM 52W HIGH</th>
          <th style="padding:10px 8px;text-align:left;font-size:11px;color:#6b7280;font-weight:600;">200-DAY MA</th>
          <th style="padding:10px 8px;text-align:left;font-size:11px;color:#6b7280;font-weight:600;">VOLUME</th>
          <th style="padding:10px 16px;text-align:center;font-size:11px;color:#6b7280;font-weight:600;">BUY SIGNAL</th>
        </tr>
      </thead>
      <tbody>
        {rows}
        {legend}
      </tbody>
    </table>

    <div style="padding:16px 28px;background:#f8fafc;border-top:1px solid #e5e7eb;font-size:11px;color:#9ca3af;">
      Data via Yahoo Finance · Prices delayed ~15 min · Not financial advice · Run by GitHub Actions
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
            signal, _ = buy_signal_score(data)
            ma_status  = "above" if data["above_ma_200"] else "below"
            vol_status = "SPIKE" if data["vol_spike"] else "normal"
            print(
                f"  {h['ticker']:5s}  "
                f"drop={data['drop_pct']:5.1f}%  "
                f"MA200={ma_status} ({data['pct_from_ma']:+.1f}%)  "
                f"vol={data['vol_ratio']:.1f}x ({vol_status})  "
                f"→ {signal}"
            )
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
