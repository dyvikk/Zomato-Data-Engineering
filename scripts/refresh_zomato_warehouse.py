"""Safely refresh the typed Zomato warehouse tables from PostgreSQL staging.

Default behavior is read-only. Pass --apply to transactionally replace rows only
in the seven project-owned public.zomato_* tables. MinIO objects, stg_* tables,
and the older dim_*/fact_* tables are never modified.
"""
from __future__ import annotations

import argparse
import getpass
import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2 import sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)

# Each tuple maps a staging table to its typed warehouse table and expected order.
LOAD_ORDER = [
    ("stg_dim_food", "zomato_dim_food"),
    ("stg_dim_restaurants", "zomato_dim_restaurants"),
    ("stg_dim_users", "zomato_dim_users"),
    ("stg_dim_menu", "zomato_dim_menu"),
    ("stg_fact_orders", "zomato_fact_orders"),
    ("stg_fact_order_items", "zomato_fact_order_items"),
    ("stg_dim_reviews", "zomato_fact_reviews"),
]
DELETE_ORDER = [target for _, target in reversed(LOAD_ORDER)]

INSERTS = {
    "zomato_dim_food": """
        INSERT INTO public.zomato_dim_food (f_id, item, veg_or_non_veg)
        SELECT f_id, item, veg_or_non_veg FROM public.stg_dim_food
    """,
    "zomato_dim_restaurants": """
        INSERT INTO public.zomato_dim_restaurants
            (id, name, city, rating, cost, cuisine, lic_no, link, address,
             rating_count_band, rating_count_lower_bound)
        SELECT id::BIGINT, name, city, NULLIF(rating, '')::NUMERIC(3,2),
               NULLIF(substring(replace(cost, ',', '') FROM '([0-9]+([.][0-9]+)?)'), '')::NUMERIC(14,2),
               cuisine, lic_no, link, address, rating_count_band,
               NULLIF(rating_count_lower_bound, '')::NUMERIC::INTEGER
        FROM public.stg_dim_restaurants
    """,
    "zomato_dim_users": """
        INSERT INTO public.zomato_dim_users
            (user_id, age, gender, marital_status, occupation, monthly_income,
             educational_qualifications, family_size)
        SELECT user_id::BIGINT, NULLIF(age, '')::NUMERIC::SMALLINT,
               gender, marital_status, occupation, monthly_income,
               educational_qualifications,
               NULLIF(family_size, '')::NUMERIC::SMALLINT
        FROM public.stg_dim_users
    """,
    "zomato_dim_menu": """
        INSERT INTO public.zomato_dim_menu (menu_id, r_id, f_id, cuisine, price)
        SELECT m.menu_id, m.r_id::BIGINT, m.f_id, m.cuisine,
               NULLIF(m.price, '')::NUMERIC(14,2)
        FROM public.stg_dim_menu AS m
        JOIN public.stg_dim_restaurants AS r ON r.id::BIGINT = m.r_id::BIGINT
        JOIN public.stg_dim_food AS f ON f.f_id = m.f_id
    """,
    "zomato_fact_orders": """
        INSERT INTO public.zomato_fact_orders
            (order_id, order_timestamp, order_date, user_id, r_id,
             restaurant_city, cuisine, items_count, sales_qty, subtotal,
             discount, delivery_fee, gst, sales_amount, currency,
             payment_method, order_status, customer_rating, delivery_time_min)
        SELECT order_id::BIGINT, NULLIF(order_timestamp, '')::TIMESTAMP,
               NULLIF(order_date, '')::DATE, user_id::BIGINT, r_id::BIGINT,
               restaurant_city, cuisine,
               NULLIF(items_count, '')::NUMERIC::INTEGER,
               NULLIF(sales_qty, '')::NUMERIC::INTEGER,
               NULLIF(subtotal, '')::NUMERIC(14,2),
               NULLIF(discount, '')::NUMERIC(14,2),
               NULLIF(delivery_fee, '')::NUMERIC(14,2),
               NULLIF(gst, '')::NUMERIC(14,2),
               NULLIF(sales_amount, '')::NUMERIC(14,2),
               currency, payment_method, order_status,
               NULLIF(customer_rating, '')::NUMERIC(3,2),
               NULLIF(delivery_time_min, '')::NUMERIC::INTEGER
        FROM public.stg_fact_orders
    """,
    "zomato_fact_order_items": """
        INSERT INTO public.zomato_fact_order_items
            (order_item_id, order_id, r_id, f_id, price, quantity, line_amount)
        SELECT order_item_id::BIGINT, order_id::BIGINT, r_id::BIGINT, f_id,
               NULLIF(price, '')::NUMERIC(14,2),
               NULLIF(quantity, '')::NUMERIC::INTEGER,
               NULLIF(line_amount, '')::NUMERIC(14,2)
        FROM public.stg_fact_order_items
    """,
    "zomato_fact_reviews": """
        INSERT INTO public.zomato_fact_reviews
            (review_id, order_id, user_id, restaurant_id, rating, review_date)
        SELECT review_id::BIGINT, order_id::BIGINT, user_id::BIGINT,
               restaurant_id::BIGINT, NULLIF(rating, '')::NUMERIC(3,2),
               NULLIF(review_date, '')::DATE
        FROM public.stg_dim_reviews
    """,
}


def connect():
    password = os.getenv("ZOMATO_PG_PASSWORD") or getpass.getpass(
        "PostgreSQL password for the local Zomato database: "
    )
    return psycopg2.connect(
        host=os.getenv("ZOMATO_PG_HOST", "localhost"),
        port=int(os.getenv("ZOMATO_PG_PORT", "5432")),
        dbname=os.getenv("ZOMATO_PG_DATABASE", "zomato_dw"),
        user=os.getenv("ZOMATO_PG_USER", "postgres"),
        password=password,
        connect_timeout=10,
    )


def require_tables(cur) -> None:
    required = [source for source, _ in LOAD_ORDER] + [target for _, target in LOAD_ORDER]
    for table in required:
        cur.execute("SELECT to_regclass(%s)", (f"public.{table}",))
        if cur.fetchone()[0] is None:
            raise RuntimeError(f"Required table is missing: public.{table}")


def count_table(cur, table: str) -> int:
    # Table names come only from the fixed constants above.
    cur.execute(sql.SQL("SELECT COUNT(*) FROM public.{}").format(sql.Identifier(table)))
    return int(cur.fetchone()[0])


def source_counts(cur) -> tuple[dict[str, int], int, int]:
    counts = {}
    for source, target in LOAD_ORDER:
        if target == "zomato_dim_menu":
            cur.execute("""
                SELECT COUNT(*)
                FROM public.stg_dim_menu AS m
                JOIN public.stg_dim_restaurants AS r ON r.id::BIGINT = m.r_id::BIGINT
                JOIN public.stg_dim_food AS f ON f.f_id = m.f_id
            """)
            counts[target] = int(cur.fetchone()[0])
        else:
            counts[target] = count_table(cur, source)
    cur.execute("""
        SELECT COUNT(*) FROM public.stg_dim_menu AS m
        WHERE NOT EXISTS (
            SELECT 1 FROM public.stg_dim_restaurants AS r
            WHERE r.id::BIGINT = m.r_id::BIGINT
        )
    """)
    missing_restaurant = int(cur.fetchone()[0])
    cur.execute("""
        SELECT COUNT(*) FROM public.stg_dim_menu AS m
        WHERE NOT EXISTS (
            SELECT 1 FROM public.stg_dim_food AS f WHERE f.f_id = m.f_id
        )
    """)
    missing_food = int(cur.fetchone()[0])
    return counts, missing_restaurant, missing_food


def check_user_columns(cur) -> None:
    cur.execute("""
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema='public' AND table_name='zomato_dim_users'
    """)
    columns = {row[0] for row in cur.fetchall()}
    forbidden = {"name", "email", "password"} & columns
    if forbidden:
        raise RuntimeError(
            "Sensitive columns found in analytics user table: "
            + ", ".join(sorted(forbidden))
        )


def dry_run(cur) -> None:
    require_tables(cur)
    counts, missing_restaurant, missing_food = source_counts(cur)
    check_user_columns(cur)
    print("READ-ONLY DRY RUN - no rows were changed.")
    print("Candidate rows from staging:")
    for table, count in counts.items():
        current = count_table(cur, table)
        print(f"  {table}: source={count:,}, current={current:,}")
    print(f"Current staging menu rows to exclude for missing restaurant: {missing_restaurant:,}")
    print(f"Current staging menu rows to exclude for missing food: {missing_food:,}")
    print("The initial 273 unmatched menu rows were excluded before staging; they remain in MinIO processed (see the data quality report).")
    print("An --apply run would refresh only the seven public.zomato_* tables.")
    print("MinIO objects, stg_* tables, and legacy dim_*/fact_* tables are not targets.")


def apply_refresh(conn) -> None:
    # This transaction only deletes/reloads tables created for the Zomato model.
    # A failure rolls back, preserving the prior committed model.
    with conn:
        with conn.cursor() as cur:
            require_tables(cur)
            counts, missing_restaurant, missing_food = source_counts(cur)
            check_user_columns(cur)
            print("Refreshing only public.zomato_* tables; one transaction will commit at the end.", flush=True)
            for table in DELETE_ORDER:
                cur.execute(sql.SQL("DELETE FROM public.{}").format(sql.Identifier(table)))
            for _, table in LOAD_ORDER:
                print(f"Loading {table}...", flush=True)
                cur.execute(INSERTS[table])
                inserted = cur.rowcount
                if inserted != counts[table]:
                    raise RuntimeError(
                        f"{table}: inserted {inserted:,}, expected {counts[table]:,}; transaction will roll back."
                    )
                print(f"  inserted {inserted:,} rows", flush=True)
            check_user_columns(cur)
            for table, expected in counts.items():
                actual = count_table(cur, table)
                if actual != expected:
                    raise RuntimeError(
                        f"{table}: found {actual:,}, expected {expected:,}; transaction will roll back."
                    )
            print(f"Menu rows excluded by current staging data: restaurants={missing_restaurant:,}, foods={missing_food:,}.")
    print("Refresh committed successfully.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="transactionally refresh only the seven zomato_* tables; default is read-only",
    )
    args = parser.parse_args()
    conn = connect()
    try:
        if args.apply:
            apply_refresh(conn)
        else:
            with conn.cursor() as cur:
                dry_run(cur)
        return 0
    except Exception as exc:
        if args.apply:
            conn.rollback()
            print(f"Refresh failed and was rolled back: {exc}")
        else:
            print(f"Dry run failed: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
