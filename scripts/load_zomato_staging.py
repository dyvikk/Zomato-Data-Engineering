"""Safely refresh PostgreSQL staging tables from MinIO's processed bucket.

Default mode is read-only. Pass --apply to replace rows only in the seven stg_*
tables, in one transaction. The script preserves all source objects and filters
menu rows whose restaurant or food IDs are missing, recording the counts in a
local JSONL audit log after a successful commit.
"""
from __future__ import annotations

import argparse
import csv
import getpass
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2 import sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env", override=False)

FILES = [
    ("food", "stg_dim_food", "f_id"),
    ("restaurant", "stg_dim_restaurants", "id"),
    ("menu", "stg_dim_menu", None),
    ("users", "stg_dim_users", None),
    ("reviews", "stg_dim_reviews", None),
    ("orders", "stg_fact_orders", None),
    ("order_items", "stg_fact_order_items", None),
]
PREFIX = "zomato data set/"
DELETE_ORDER = [stage for _, stage, _ in reversed(FILES)]
AUDIT_LOG = PROJECT_ROOT / "reports" / "zomato_stage_load_audit.jsonl"


def connect_db():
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


def source_key(name: str) -> str:
    return f"{PREFIX}{name}.csv"


def inspect_stage_schema(cur) -> dict[str, list[str]]:
    result = {}
    for _, table, _ in FILES:
        cur.execute("""
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_schema='public' AND table_name=%s
            ORDER BY ordinal_position
        """, (table,))
        rows = cur.fetchall()
        if not rows:
            raise RuntimeError(f"Required staging table is missing: public.{table}")
        if any(data_type != "text" for _, data_type in rows):
            raise RuntimeError(f"Expected all-text staging columns in public.{table}")
        result[table] = [column for column, _ in rows]
    return result


def read_csv_stream(s3, bucket: str, key: str):
    response = s3.get_object(Bucket=bucket, Key=key)
    text = io.TextIOWrapper(response["Body"], encoding="utf-8-sig", newline="")
    return response, text


def read_header_s3(s3, bucket: str, key: str) -> list[str]:
    response = s3.get_object(Bucket=bucket, Key=key, Range="bytes=0-65535")
    try:
        text = response["Body"].read().decode("utf-8-sig", errors="strict")
        return next(csv.reader(io.StringIO(text, newline="")))
    finally:
        response["Body"].close()


def collect_id_set(reader, column: str, label: str) -> tuple[set[str], int]:
    if column not in (reader.fieldnames or []):
        raise RuntimeError(f"{label} is missing required ID column {column!r}")
    values: set[str] = set()
    rows = missing = duplicates = 0
    for row in reader:
        rows += 1
        value = (row.get(column) or "").strip()
        if not value:
            missing += 1
        elif value in values:
            duplicates += 1
        else:
            values.add(value)
    if missing or duplicates:
        raise RuntimeError(
            f"{label}.{column} must be present and unique; missing={missing}, duplicates={duplicates}"
        )
    return values, rows


def load_reference_ids_from_s3(s3, bucket: str) -> tuple[set[str], set[str], dict[str, int]]:
    sets = {}
    stats = {}
    for name, _, id_column in FILES:
        if name not in {"food", "restaurant"}:
            continue
        response, text = read_csv_stream(s3, bucket, source_key(name))
        try:
            reader = csv.DictReader(text)
            ids, rows = collect_id_set(reader, id_column, name)
            sets[name] = ids
            stats[name] = rows
        finally:
            text.close()
            response["Body"].close()
    return sets["restaurant"], sets["food"], stats


def filter_menu_stream(
    source, destination, restaurants: set[str], foods: set[str]
) -> dict[str, int]:
    reader = csv.DictReader(source)
    fields = reader.fieldnames or []
    if not {"r_id", "f_id"}.issubset(fields):
        raise RuntimeError("menu.csv must contain r_id and f_id columns")
    writer = csv.DictWriter(destination, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    rows = excluded_restaurant = excluded_food = excluded = loaded = 0
    for row in reader:
        rows += 1
        bad_restaurant = (row.get("r_id") or "").strip() not in restaurants
        bad_food = (row.get("f_id") or "").strip() not in foods
        excluded_restaurant += int(bad_restaurant)
        excluded_food += int(bad_food)
        if bad_restaurant or bad_food:
            excluded += 1
            continue
        writer.writerow(row)
        loaded += 1
    return {
        "source_rows": rows,
        "loaded_rows": loaded,
        "excluded_rows": excluded,
        "missing_restaurant": excluded_restaurant,
        "missing_food": excluded_food,
    }


def row_count(cur, table: str) -> int:
    cur.execute(sql.SQL("SELECT COUNT(*) FROM public.{}").format(sql.Identifier(table)))
    return int(cur.fetchone()[0])


def prepare_sources(s3, bucket: str, destination: Path) -> tuple[dict[str, Path], dict[str, int]]:
    """Download processed CSVs and create a filtered temporary menu file."""
    paths = {}
    restaurants, foods, ref_stats = load_reference_ids_from_s3(s3, bucket)
    print(f"Reference IDs checked: restaurants={ref_stats['restaurant']:,}, foods={ref_stats['food']:,}")
    menu_response, menu_text = read_csv_stream(s3, bucket, source_key("menu"))
    try:
        filtered_path = destination / "menu_valid.csv"
        with filtered_path.open("w", encoding="utf-8", newline="") as out:
            menu_stats = filter_menu_stream(menu_text, out, restaurants, foods)
    finally:
        menu_text.close()
        menu_response["Body"].close()
    paths["menu"] = filtered_path
    for name, _, _ in FILES:
        if name == "menu":
            continue
        path = destination / f"{name}.csv"
        print(f"Downloading {source_key(name)}", flush=True)
        s3.download_file(bucket, source_key(name), str(path))
        paths[name] = path
    return paths, {**ref_stats, **menu_stats}


def validate_headers(schemas: dict[str, list[str]], paths: dict[str, Path]) -> None:
    for name, table, _ in FILES:
        path = paths[name]
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            header = next(csv.reader(stream))
        if header != schemas[table]:
            raise RuntimeError(
                f"Header mismatch for {name}.csv vs {table}: "
                f"source={header}, staging={schemas[table]}"
            )


def dry_run(s3, conn, config) -> None:
    with conn.cursor() as cur:
        schemas = inspect_stage_schema(cur)
        current = {table: row_count(cur, table) for _, table, _ in FILES}
    for name, _, _ in FILES:
        key = source_key(name)
        head = s3.head_object(Bucket=config.bucket_processed, Key=key)
        print(f"Source {name}.csv: {head['ContentLength']:,} bytes")
    with tempfile.TemporaryDirectory(prefix="zomato-stage-dryrun-") as td:
        paths, stats = prepare_sources(s3, config.bucket_processed, Path(td))
        validate_headers(schemas, paths)
    print("READ-ONLY DRY RUN - no database or MinIO objects were changed.")
    for _, table, _ in FILES:
        print(f"  {table}: current rows={current[table]:,}")
    print(
        "Menu preview: "
        f"source={stats['source_rows']:,}, loadable={stats['loaded_rows']:,}, "
        f"excluded={stats['excluded_rows']:,} "
        f"(missing restaurant={stats['missing_restaurant']:,}, "
        f"missing food={stats['missing_food']:,})"
    )
    print("CSV headers match the existing all-text staging tables.")


def apply_refresh(s3, conn, config) -> None:
    with tempfile.TemporaryDirectory(prefix="zomato-stage-load-") as td:
        paths, stats = prepare_sources(s3, config.bucket_processed, Path(td))
        with conn.cursor() as cur:
            schemas = inspect_stage_schema(cur)
        validate_headers(schemas, paths)
        counts = {}
        with conn:
            with conn.cursor() as cur:
                # Confirm targets and schemas again inside the transaction before any delete.
                schemas = inspect_stage_schema(cur)
                validate_headers(schemas, paths)
                print("Refreshing only public.stg_* tables in one transaction.", flush=True)
                for table in DELETE_ORDER:
                    cur.execute(sql.SQL("DELETE FROM public.{}").format(sql.Identifier(table)))
                for name, table, _ in FILES:
                    path = paths[name]
                    columns = schemas[table]
                    statement = sql.SQL(
                        "COPY public.{} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE, ENCODING 'UTF8')"
                    ).format(sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, columns)))
                    print(f"Loading {name}.csv -> {table}", flush=True)
                    with path.open("r", encoding="utf-8-sig", newline="") as stream:
                        cur.copy_expert(statement.as_string(conn), stream)
                    copied = cur.rowcount
                    if name == "menu":
                        expected = stats["loaded_rows"]
                    else:
                        cur.execute(sql.SQL("SELECT COUNT(*) FROM public.{}").format(sql.Identifier(table)))
                        expected = int(cur.fetchone()[0])
                    if copied != expected:
                        raise RuntimeError(
                            f"{table}: COPY loaded {copied:,}, expected {expected:,}; rolling back"
                        )
                    counts[table] = copied
                    print(f"  verified {copied:,} rows", flush=True)
                cur.execute("""
                    SELECT column_name FROM information_schema.columns
                    WHERE table_schema='public' AND table_name='stg_dim_users'
                """)
                user_columns = {row[0] for row in cur.fetchall()}
                if {"email", "password"} & user_columns:
                    raise RuntimeError("Sensitive email/password columns found in stg_dim_users")
        # Keep an audit record without storing row data or credentials.
        audit = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "bucket": config.bucket_processed,
            "source_rows": stats["source_rows"],
            "loaded_rows": stats["loaded_rows"],
            "excluded_menu_rows": stats["excluded_rows"],
            "excluded_missing_restaurant": stats["missing_restaurant"],
            "excluded_missing_food": stats["missing_food"],
            "staging_rows": counts,
        }
        try:
            AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
            with AUDIT_LOG.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(audit, sort_keys=True) + "\n")
        except OSError as exc:
            print(f"Warning: staging committed but local audit log could not be written: {exc}")
        print("Staging refresh committed.")
        print(
            f"Menu rows excluded: {stats['excluded_rows']:,} "
            f"(restaurant={stats['missing_restaurant']:,}, food={stats['missing_food']:,})."
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="transactionally replace rows in the seven stg_* tables; default is read-only",
    )
    args = parser.parse_args()
    from src.config import load_minio_config
    from src.storage.minio_client import create_s3_client

    config = load_minio_config()
    s3 = create_s3_client(config)
    conn = None
    try:
        conn = connect_db()
        if args.apply:
            apply_refresh(s3, conn, config)
        else:
            dry_run(s3, conn, config)
        return 0
    except Exception as exc:
        if conn and args.apply:
            conn.rollback()
            print(f"Staging refresh failed and was rolled back: {exc}")
        else:
            print(f"Dry run failed: {exc}")
        return 1
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
