"""Interactive, read-only Streamlit dashboard for the Zomato warehouse."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pandas as pd
import psycopg2
import streamlit as st
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env", override=False)

st.set_page_config(page_title="Zomato Analytics", page_icon="🍽️", layout="wide")


@st.cache_data(ttl=300, show_spinner=False)
def load_dashboard(start_date: date, end_date: date, password: str):
    """Fetch only aggregate results from PostgreSQL using a read-only connection."""
    conn = psycopg2.connect(
        host=os.getenv("ZOMATO_PG_HOST", "localhost"),
        port=int(os.getenv("ZOMATO_PG_PORT", "5432")),
        dbname=os.getenv("ZOMATO_PG_DATABASE", "zomato_dw"),
        user=os.getenv("ZOMATO_PG_USER", "postgres"),
        password=password,
        connect_timeout=10,
        application_name="zomato_streamlit_readonly",
        options="-c default_transaction_read_only=on",
    )
    conn.set_session(readonly=True, autocommit=False)
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '180s'")
            cur.execute(
                """SELECT COUNT(*) AS orders,
                          COUNT(*) FILTER (WHERE order_status = 'Delivered') AS delivered,
                          COALESCE(SUM(sales_amount) FILTER (WHERE order_status = 'Delivered'), 0) AS sales,
                          AVG(sales_amount) FILTER (WHERE order_status = 'Delivered') AS average_order
                   FROM public.zomato_fact_orders
                   WHERE order_date >= %s AND order_date <= %s""",
                (start_date, end_date),
            )
            summary = cur.fetchone()

            cur.execute(
                """SELECT order_status, COUNT(*) AS orders
                   FROM public.zomato_fact_orders
                   WHERE order_date >= %s AND order_date <= %s
                   GROUP BY order_status ORDER BY orders DESC""",
                (start_date, end_date),
            )
            statuses = pd.DataFrame(cur.fetchall(), columns=["Status", "Orders"])

            cur.execute(
                """SELECT date_trunc('month', order_date)::date AS month,
                          COALESCE(SUM(sales_amount) FILTER (WHERE order_status = 'Delivered'), 0) AS sales
                   FROM public.zomato_fact_orders
                   WHERE order_date >= %s AND order_date <= %s
                   GROUP BY 1 ORDER BY 1""",
                (start_date, end_date),
            )
            monthly = pd.DataFrame(cur.fetchall(), columns=["Month", "Delivered sales"])

            cur.execute(
                """SELECT COALESCE(NULLIF(BTRIM(restaurant_city), ''), 'Unknown') AS city,
                          COUNT(*) FILTER (WHERE order_status = 'Delivered') AS delivered_orders,
                          COALESCE(SUM(sales_amount) FILTER (WHERE order_status = 'Delivered'), 0) AS sales
                   FROM public.zomato_fact_orders
                   WHERE order_date >= %s AND order_date <= %s
                   GROUP BY 1 ORDER BY sales DESC LIMIT 10""",
                (start_date, end_date),
            )
            cities = pd.DataFrame(cur.fetchall(), columns=["City", "Delivered orders", "Delivered sales"])

            cur.execute(
                """SELECT AVG(r.rating)
                   FROM public.zomato_fact_reviews AS r
                   WHERE r.review_date >= %s AND r.review_date <= %s""",
                (start_date, end_date),
            )
            average_rating = cur.fetchone()[0]

        conn.rollback()
        return summary, statuses, monthly, cities, average_rating
    finally:
        conn.close()


st.title("🍽️ Zomato Analytics")
st.caption("Interactive, read-only view of the project’s PostgreSQL warehouse.")

with st.sidebar:
    st.header("Dashboard settings")
    st.caption(
        f"Database: {os.getenv('ZOMATO_PG_DATABASE', 'zomato_dw')} · "
        f"Host: {os.getenv('ZOMATO_PG_HOST', 'localhost')}"
    )
    env_password = os.getenv("ZOMATO_PG_PASSWORD", "")
    password = env_password or st.text_input(
        "PostgreSQL password", type="password", help="Used for this dashboard session only."
    )
    start_date = st.date_input("From", value=date(2024, 1, 1))
    end_date = st.date_input("To", value=date(2026, 6, 30))
    refresh = st.button("Refresh data", use_container_width=True)
    if refresh:
        st.cache_data.clear()

if start_date > end_date:
    st.error("The start date must be earlier than or equal to the end date.")
    st.stop()
if not password:
    st.info("Enter your PostgreSQL password in the sidebar to load the dashboard.")
    st.stop()

try:
    with st.spinner("Reading summary data from PostgreSQL…"):
        summary, statuses, monthly, cities, average_rating = load_dashboard(
            start_date, end_date, password
        )
except psycopg2.Error as exc:
    st.error("Could not read the warehouse. Check that PostgreSQL is running, the .env settings are correct, and the project tables have been loaded.")
    st.caption(str(exc).splitlines()[0])
    st.stop()

order_count, delivered_count, delivered_sales, average_order = summary
if order_count == 0:
    st.warning("No orders were found in this date range. Try a different range.")
    st.stop()

st.caption(f"Showing {start_date:%d %b %Y} to {end_date:%d %b %Y} · INR")
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Orders", f"{int(order_count):,}")
k2.metric("Delivered", f"{int(delivered_count):,}", f"{delivered_count / order_count:.1%} of orders")
k3.metric("Delivered sales", f"₹{float(delivered_sales):,.0f}")
k4.metric("Average delivered order", f"₹{float(average_order or 0):,.2f}")
k5.metric("Average review", f"{float(average_rating):.2f} / 5" if average_rating is not None else "No ratings")

left, right = st.columns([1.5, 1])
with left:
    st.subheader("Monthly delivered sales")
    if monthly.empty:
        st.info("No monthly data for this date range.")
    else:
        monthly["Month"] = pd.to_datetime(monthly["Month"])
        st.line_chart(monthly.set_index("Month"), y="Delivered sales", y_label="INR")
with right:
    st.subheader("Orders by status")
    if statuses.empty:
        st.info("No status data for this date range.")
    else:
        st.bar_chart(statuses.set_index("Status"), y="Orders", horizontal=True)

st.subheader("Top cities by delivered sales")
if cities.empty:
    st.info("No city data for this date range.")
else:
    st.dataframe(
        cities,
        hide_index=True,
        use_container_width=True,
        column_config={
            "Delivered sales": st.column_config.NumberColumn(format="₹%.2f"),
            "Delivered orders": st.column_config.NumberColumn(format="%d"),
        },
    )

st.caption("This dashboard runs aggregate SELECT queries only. It does not change PostgreSQL data.")
