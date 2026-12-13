"""Build a current, read-only analytics overview from the typed Zomato warehouse."""
from __future__ import annotations

import argparse
import getpass
import html
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "outputs" / "zomato-dashboard.html"
load_dotenv(ROOT / ".env", override=False)


def connect():
    password = os.getenv("ZOMATO_PG_PASSWORD") or getpass.getpass(
        "PostgreSQL password for the local Zomato database: "
    )
    conn = psycopg2.connect(
        host=os.getenv("ZOMATO_PG_HOST", "localhost"),
        port=int(os.getenv("ZOMATO_PG_PORT", "5432")),
        dbname=os.getenv("ZOMATO_PG_DATABASE", "zomato_dw"),
        user=os.getenv("ZOMATO_PG_USER", "postgres"),
        password=password,
        connect_timeout=10,
        application_name="zomato_dashboard_readonly",
    )
    conn.set_session(readonly=True, autocommit=False)
    return conn


def load_data(conn):
    with conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '180s'")
        cur.execute("""
            WITH orders AS (
                SELECT order_status, date_trunc('month', order_date)::date AS month,
                       sales_amount
                FROM public.zomato_fact_orders
            )
            SELECT GROUPING(order_status) AS status_grouped,
                   GROUPING(month) AS month_grouped,
                   order_status, month, COUNT(*) AS order_count,
                   COUNT(*) FILTER (WHERE order_status = 'Delivered') AS delivered_count,
                   COALESCE(SUM(sales_amount) FILTER
                       (WHERE order_status = 'Delivered'), 0) AS delivered_sales
            FROM orders
            GROUP BY GROUPING SETS ((), (order_status), (month))
        """)
        total = None
        statuses = []
        months = []
        for sg, mg, status, month, count, delivered, sales in cur.fetchall():
            if sg == 1 and mg == 1:
                total = (int(count), int(delivered), float(sales))
            elif sg == 0:
                statuses.append((str(status or "Unknown"), int(count)))
            elif mg == 0:
                months.append((month.strftime("%Y-%m"), float(sales)))
        if total is None:
            raise RuntimeError("No summary row returned from public.zomato_fact_orders")
        cur.execute("SELECT AVG(rating) FROM public.zomato_fact_reviews")
        review = cur.fetchone()[0]
        return {
            "total": total[0], "delivered": total[1], "sales": total[2],
            "average_order": total[2] / total[1] if total[1] else 0,
            "average_review": float(review) if review is not None else None,
            "statuses": sorted(statuses, key=lambda item: item[1], reverse=True),
            "months": sorted(months),
        }


def money(value: float, decimals: int = 0) -> str:
    return f"₹{value:,.{decimals}f}"


def render_status_rows(statuses):
    maximum = max((count for _, count in statuses), default=1)
    rows = []
    colors = {"Delivered": "#188653", "Cancelled": "#dc7542", "Refunded": "#87918b"}
    for name, count in statuses:
        width = max(0.5, count / maximum * 100)
        color = colors.get(name, "#587d68")
        rows.append(
            f'<div class="barrow"><span class="status">{html.escape(name)}</span>'
            f'<div class="track" role="img" aria-label="{html.escape(name)}: {count:,} orders">'
            f'<div class="bar" style="width:{width:.3f}%;background:{color}"></div></div>'
            f'<span class="count">{count:,}</span></div>'
        )
    return "\n".join(rows)


def render_monthly_chart(months):
    if not months:
        return '<p class="hint">No monthly order data is available.</p>'
    width, height = 1100, 340
    left, right, top, bottom = 64, 20, 18, 58
    plot_w, plot_h = width - left - right, height - top - bottom
    maximum = max((sales for _, sales in months), default=1) or 1
    step = plot_w / len(months)
    bar_w = max(3, step * 0.66)
    bars, labels = [], []
    for i, (month, sales) in enumerate(months):
        bar_h = sales / maximum * plot_h
        x = left + i * step + (step - bar_w) / 2
        y = top + plot_h - bar_h
        label = datetime.strptime(month, "%Y-%m").strftime("%b %Y")
        bars.append(f'<g><title>{html.escape(label)}: {money(sales)}</title><rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="3" fill="#188653"/></g>')
        if i % 3 == 0 or i == len(months) - 1:
            tx = left + i * step + step / 2
            labels.append(f'<text x="{tx:.1f}" y="{height - 24}" text-anchor="middle">{html.escape(label)}</text>')
    axis_y = top + plot_h
    return (
        f'<svg class="monthly" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Monthly delivered sales from {html.escape(months[0][0])} to {html.escape(months[-1][0])}, in Indian rupees">'
        f'<text x="{left}" y="13">{money(maximum)} max</text>'
        f'<line x1="{left}" y1="{axis_y}" x2="{width-right}" y2="{axis_y}" stroke="#d9dfda"/>'
        + "".join(bars) + "".join(labels) + "</svg>"
    )


def build_page(data) -> str:
    total, delivered, sales = data["total"], data["delivered"], data["sales"]
    period = "—"
    if data["months"]:
        period = f"{data['months'][0][0]} – {data['months'][-1][0]}"
    review = f"{data['average_review']:.2f} / 5" if data["average_review"] is not None else "No ratings"
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Zomato Analytics Overview</title><style>
:root{{--ink:#202522;--muted:#66706a;--line:#e6e9e6;--paper:#f7f8f6;--white:#fff;--green:#188653;--mint:#e8f5ed}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 Segoe UI,Arial,sans-serif}}.wrap{{max-width:1160px;margin:auto;padding:36px 28px 52px}}.eyebrow{{color:var(--green);font-size:.82rem;font-weight:700;letter-spacing:.1em;text-transform:uppercase}}h1{{font-size:clamp(1.8rem,4vw,2.7rem);line-height:1.1;margin:.45rem 0}}.sub{{color:var(--muted);margin:.55rem 0 1.6rem}}.period{{display:inline-block;background:var(--mint);color:#11663f;border-radius:999px;padding:6px 12px;font-size:.84rem;font-weight:600}}.kpis{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:22px 0 28px}}.kpi,.panel{{background:var(--white);border:1px solid var(--line);border-radius:14px}}.kpi{{padding:18px 20px;min-height:112px}}.label,.hint,.unit{{color:var(--muted)}}.label{{font-size:.88rem}}.value{{display:block;font-size:clamp(1.35rem,3vw,1.9rem);font-weight:700;letter-spacing:-.03em;margin-top:8px;font-variant-numeric:tabular-nums}}.unit{{display:block;font-size:.8rem;margin-top:3px}}.layout{{display:grid;grid-template-columns:1.2fr .8fr;gap:18px}}.panel{{padding:22px}}.panel h2{{font-size:1.1rem;margin:0}}.hint{{font-size:.85rem;margin:.35rem 0 1.2rem}}.monthly{{display:block;width:100%;height:auto;overflow:visible}}.monthly text{{fill:var(--muted);font-size:12px}}.barrow{{display:grid;grid-template-columns:105px 1fr minmax(80px,120px);gap:12px;align-items:center;margin:17px 0}}.status{{font-weight:600}}.track{{height:13px;background:#edf0ed;border-radius:20px;overflow:hidden}}.bar{{height:100%;border-radius:20px}}.count{{text-align:right;font-variant-numeric:tabular-nums;font-size:.9rem}}.insight{{padding:14px 0;border-bottom:1px solid var(--line)}}.insight:last-child{{border:0;padding-bottom:0}}.insight strong{{display:block;font-size:1.05rem;margin-top:3px}}.note{{background:#f1f5f1;border-radius:10px;padding:13px 15px;color:#4e5b52;font-size:.88rem;margin-top:18px}}.footer{{border-top:1px solid var(--line);margin-top:24px;padding-top:15px;color:var(--muted);font-size:.82rem}}@media(max-width:760px){{.wrap{{padding:24px 16px 36px}}.kpis{{grid-template-columns:repeat(2,minmax(0,1fr))}}.layout{{grid-template-columns:1fr}}.barrow{{grid-template-columns:88px 1fr minmax(78px,100px);gap:8px}}}}@media(max-width:380px){{.barrow{{grid-template-columns:78px 1fr 74px;font-size:.87rem}}.kpi,.panel{{padding:15px}}}}
</style></head><body><main class="wrap"><div class="eyebrow">Zomato · Data Engineering Project</div><h1>Analytics overview</h1>
<p class="sub">Order activity and sales from the current project warehouse.</p><span class="period">{html.escape(period)} · INR</span>
<section class="kpis" aria-label="Key project metrics"><div class="kpi"><span class="label">Orders loaded</span><strong class="value">{total:,}</strong><span class="unit">All order statuses</span></div>
<div class="kpi"><span class="label">Delivered orders</span><strong class="value">{delivered:,}</strong><span class="unit">{(delivered/total*100 if total else 0):.1f}% of orders</span></div>
<div class="kpi"><span class="label">Delivered sales</span><strong class="value">{money(sales/1_000_000_000,2)}B</strong><span class="unit">{money(sales)} total</span></div>
<div class="kpi"><span class="label">Average delivered order</span><strong class="value">{money(data['average_order'],2)}</strong><span class="unit">Sales per delivered order</span></div></section>
<section class="layout"><article class="panel" aria-labelledby="monthly-title"><h2 id="monthly-title">Monthly delivered sales</h2><p class="hint">Indian rupees (₹). Hover or focus a bar for its exact value.</p>{render_monthly_chart(data['months'])}</article>
<article class="panel" aria-labelledby="status-title"><h2 id="status-title">Order status</h2><p class="hint">Bar lengths share one scale; counts are shown beside them.</p>{render_status_rows(data['statuses'])}<div class="note">Only delivered orders count toward delivered sales. Cancelled and refunded orders remain visible in the status totals.</div>
<div class="insight"><span class="label">Average review rating</span><strong>{review}</strong></div></article></section>
<footer class="footer">Read-only summary of the typed PostgreSQL warehouse. Updated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} when this page was generated.</footer></main></body></html>'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT,
                        help=f"HTML output path (default: {OUTPUT})")
    args = parser.parse_args()
    conn = connect()
    try:
        data = load_data(conn)
        conn.rollback()  # Ends the read-only transaction; no database changes are made.
    finally:
        conn.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(build_page(data), encoding="utf-8")
    print(f"Dashboard updated: {args.output}")
    print(f"Orders: {data['total']:,}; delivered: {data['delivered']:,}; sales: INR {data['sales']:,.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
