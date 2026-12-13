"""Read-only integrity check for the typed Zomato warehouse."""
from __future__ import annotations

import getpass
import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2 import sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)

TABLES = [
    "stg_dim_food",
    "stg_dim_restaurants",
    "stg_dim_menu",
    "stg_dim_users",
    "stg_dim_reviews",
    "stg_fact_orders",
    "stg_fact_order_items",
    "zomato_dim_food",
    "zomato_dim_restaurants",
    "zomato_dim_users",
    "zomato_dim_menu",
    "zomato_fact_orders",
    "zomato_fact_order_items",
    "zomato_fact_reviews",
]

COUNT_PAIRS = [
    ("stg_dim_food", "zomato_dim_food"),
    ("stg_dim_restaurants", "zomato_dim_restaurants"),
    ("stg_dim_users", "zomato_dim_users"),
    ("stg_dim_menu", "zomato_dim_menu"),
    ("stg_fact_orders", "zomato_fact_orders"),
    ("stg_fact_order_items", "zomato_fact_order_items"),
    ("stg_dim_reviews", "zomato_fact_reviews"),
]

PRIMARY_KEYS = {
    "zomato_dim_food": ("f_id",),
    "zomato_dim_restaurants": ("id",),
    "zomato_dim_users": ("user_id",),
    "zomato_dim_menu": ("menu_id", "f_id"),
    "zomato_fact_orders": ("order_id",),
    "zomato_fact_order_items": ("order_item_id",),
    "zomato_fact_reviews": ("review_id",),
}

FOREIGN_KEYS = [
    (
        "menu rows reference restaurants",
        """SELECT COUNT(*) FROM public.zomato_dim_menu c
           LEFT JOIN public.zomato_dim_restaurants p ON p.id = c.r_id
           WHERE p.id IS NULL""",
    ),
    (
        "menu rows reference foods",
        """SELECT COUNT(*) FROM public.zomato_dim_menu c
           LEFT JOIN public.zomato_dim_food p ON p.f_id = c.f_id
           WHERE p.f_id IS NULL""",
    ),
    (
        "orders reference users",
        """SELECT COUNT(*) FROM public.zomato_fact_orders c
           LEFT JOIN public.zomato_dim_users p ON p.user_id = c.user_id
           WHERE p.user_id IS NULL""",
    ),
    (
        "orders reference restaurants",
        """SELECT COUNT(*) FROM public.zomato_fact_orders c
           LEFT JOIN public.zomato_dim_restaurants p ON p.id = c.r_id
           WHERE p.id IS NULL""",
    ),
    (
        "order items reference orders",
        """SELECT COUNT(*) FROM public.zomato_fact_order_items c
           LEFT JOIN public.zomato_fact_orders p ON p.order_id = c.order_id
           WHERE p.order_id IS NULL""",
    ),
    (
        "order items reference restaurants",
        """SELECT COUNT(*) FROM public.zomato_fact_order_items c
           LEFT JOIN public.zomato_dim_restaurants p ON p.id = c.r_id
           WHERE p.id IS NULL""",
    ),
    (
        "order items reference foods",
        """SELECT COUNT(*) FROM public.zomato_fact_order_items c
           LEFT JOIN public.zomato_dim_food p ON p.f_id = c.f_id
           WHERE p.f_id IS NULL""",
    ),
    (
        "reviews reference orders",
        """SELECT COUNT(*) FROM public.zomato_fact_reviews c
           LEFT JOIN public.zomato_fact_orders p ON p.order_id = c.order_id
           WHERE p.order_id IS NULL""",
    ),
    (
        "reviews reference users",
        """SELECT COUNT(*) FROM public.zomato_fact_reviews c
           LEFT JOIN public.zomato_dim_users p ON p.user_id = c.user_id
           WHERE p.user_id IS NULL""",
    ),
    (
        "reviews reference restaurants",
        """SELECT COUNT(*) FROM public.zomato_fact_reviews c
           LEFT JOIN public.zomato_dim_restaurants p ON p.id = c.restaurant_id
           WHERE p.id IS NULL""",
    ),
]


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
        application_name="zomato_warehouse_verifier",
    )
    conn.set_session(readonly=True, autocommit=False)
    return conn


def table_count(cur, table: str) -> int:
    cur.execute(sql.SQL("SELECT COUNT(*) FROM public.{}").format(sql.Identifier(table)))
    return int(cur.fetchone()[0])


def table_columns(cur, table: str) -> set[str]:
    cur.execute(
        """SELECT column_name FROM information_schema.columns
           WHERE table_schema = 'public' AND table_name = %s""",
        (table,),
    )
    return {row[0] for row in cur.fetchall()}


def verify(cur) -> tuple[list[tuple[bool, str, str]], dict[str, int]]:
    checks: list[tuple[bool, str, str]] = []

    missing = []
    for table in TABLES:
        cur.execute("SELECT to_regclass(%s)", (f"public.{table}",))
        if cur.fetchone()[0] is None:
            missing.append(table)
    if missing:
        checks.append((False, "required tables exist", ", ".join(missing)))
        return checks, {}
    checks.append((True, "all 14 project tables exist", "staging + typed warehouse"))

    counts = {table: table_count(cur, table) for table in TABLES}
    for stage, warehouse in COUNT_PAIRS:
        ok = counts[stage] == counts[warehouse]
        checks.append(
            (
                ok,
                f"row count: {warehouse}",
                f"staging={counts[stage]:,}; warehouse={counts[warehouse]:,}",
            )
        )

    cur.execute(
        """SELECT COUNT(*) FROM information_schema.columns
           WHERE table_schema = 'public'
             AND left(table_name, 4) = 'stg_'
             AND data_type <> 'text'"""
    )
    non_text_columns = int(cur.fetchone()[0])
    checks.append(
        (
            non_text_columns == 0,
            "staging columns use TEXT",
            f"non-TEXT columns={non_text_columns}",
        )
    )

    for table, columns in PRIMARY_KEYS.items():
        quoted_columns = sql.SQL(", ").join(map(sql.Identifier, columns))
        null_predicate = sql.SQL(" OR ").join(
            sql.SQL("{} IS NULL").format(sql.Identifier(column)) for column in columns
        )
        cur.execute(
            sql.SQL("SELECT COUNT(*) FROM public.{} WHERE {}").format(
                sql.Identifier(table), null_predicate
            )
        )
        null_keys = int(cur.fetchone()[0])
        cur.execute(
            sql.SQL(
                "SELECT COUNT(*) FROM (SELECT {} FROM public.{} "
                "GROUP BY {} HAVING COUNT(*) > 1) duplicates"
            ).format(quoted_columns, sql.Identifier(table), quoted_columns)
        )
        duplicate_keys = int(cur.fetchone()[0])
        ok = null_keys == 0 and duplicate_keys == 0
        checks.append(
            (
                ok,
                f"primary key: {table} ({', '.join(columns)})",
                f"null keys={null_keys:,}; duplicate keys={duplicate_keys:,}",
            )
        )

    for label, statement in FOREIGN_KEYS:
        cur.execute(statement)
        orphans = int(cur.fetchone()[0])
        checks.append((orphans == 0, label, f"unmatched rows={orphans:,}"))

    forbidden_user_columns = {"name", "email", "password"} & table_columns(
        cur, "zomato_dim_users"
    )
    checks.append(
        (
            not forbidden_user_columns,
            "typed user dimension excludes personal identifiers",
            "columns found=" + (", ".join(sorted(forbidden_user_columns)) or "none"),
        )
    )

    forbidden_review_columns = {"comment", "comments", "review", "review_text"} & table_columns(
        cur, "zomato_fact_reviews"
    )
    checks.append(
        (
            not forbidden_review_columns,
            "typed review fact excludes free-text comments",
            "columns found=" + (", ".join(sorted(forbidden_review_columns)) or "none"),
        )
    )
    return checks, counts


def main() -> int:
    conn = None
    try:
        conn = connect()
        with conn.cursor() as cur:
            checks, counts = verify(cur)
        conn.rollback()
        print("READ-ONLY ZOMATO WAREHOUSE VERIFICATION")
        print(f"Database: {os.getenv('ZOMATO_PG_DATABASE', 'zomato_dw')}")
        if counts:
            print("Current row counts:")
            for table, count in counts.items():
                print(f"  {table}: {count:,}")
        failures = 0
        for ok, label, detail in checks:
            status = "PASS" if ok else "FAIL"
            failures += not ok
            print(f"{status}: {label} ({detail})")
        if failures:
            print(f"Verification failed: {failures} check(s) need attention.")
            return 1
        print(f"Verification passed: {len(checks)} checks; no database rows were changed.")
        return 0
    except Exception as exc:
        print(f"Verification could not complete: {exc}")
        return 1
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
