"""Validate and standardize the seven local Zomato CSVs without changing inputs.

The cleaner trims cell whitespace and converts common missing-value markers to
empty CSV fields. It keeps all rows, including menu rows with unmatched IDs, and
writes a JSON quality report next to the cleaned outputs. The staging loader is
responsible for excluding invalid menu relationships from PostgreSQL.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

HEADERS = {
    "food": ["f_id", "item", "veg_or_non_veg"],
    "restaurant": [
        "id", "name", "city", "rating", "cost", "cuisine", "lic_no", "link",
        "address", "menu", "rating_count_band", "rating_count_lower_bound",
    ],
    "menu": ["menu_id", "r_id", "f_id", "cuisine", "price"],
    "users": [
        "user_id", "name", "age", "gender", "marital_status", "occupation",
        "monthly_income", "educational_qualifications", "family_size",
    ],
    "reviews": ["review_id", "order_id", "user_id", "restaurant_id", "rating", "comment", "review_date"],
    "orders": [
        "order_id", "order_timestamp", "order_date", "user_id", "r_id",
        "restaurant_city", "cuisine", "items_count", "sales_qty", "subtotal",
        "discount", "delivery_fee", "gst", "sales_amount", "currency",
        "payment_method", "order_status", "customer_rating", "delivery_time_min",
    ],
    "order_items": ["order_item_id", "order_id", "r_id", "f_id", "price", "quantity", "line_amount"],
}
MISSING_MARKERS = {"--", "null", "none", "n/a", "na"}


def normalize(value: str | None) -> tuple[str, bool]:
    cleaned = (value or "").strip()
    if cleaned.casefold() in MISSING_MARKERS:
        cleaned = ""
    return cleaned, cleaned != (value or "")


def clean_file(
    name: str,
    source: Path,
    destination: Path,
    *,
    overwrite: bool,
    reference_ids: dict[str, set[str]],
) -> dict[str, int]:
    if not source.is_file():
        raise FileNotFoundError(f"Missing source CSV: {source}")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Output already exists: {destination}. Use --overwrite to replace generated output.")

    rows = normalized_cells = missing_restaurant = missing_food = 0
    primary_ids: set[str] = set()
    primary_column = {"food": "f_id", "restaurant": "id"}.get(name)
    with source.open("r", encoding="utf-8-sig", newline="") as input_stream:
        reader = csv.reader(input_stream)
        header = next(reader, None)
        expected = HEADERS[name]
        if header != expected:
            raise ValueError(
                f"Unexpected header in {source.name}. Expected {expected!r}; got {header!r}."
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("w" if overwrite else "x", encoding="utf-8", newline="") as output_stream:
            writer = csv.writer(output_stream, lineterminator="\n")
            writer.writerow(expected)
            for line_number, row in enumerate(reader, start=2):
                if len(row) != len(expected):
                    raise ValueError(
                        f"{source.name}:{line_number} has {len(row)} fields; expected {len(expected)}."
                    )
                values = []
                for cell in row:
                    value, changed = normalize(cell)
                    normalized_cells += int(changed)
                    values.append(value)
                record = dict(zip(expected, values))

                if primary_column:
                    key = record[primary_column]
                    if not key:
                        raise ValueError(f"{source.name}:{line_number} has a blank {primary_column}.")
                    if key in primary_ids:
                        raise ValueError(f"{source.name}:{line_number} duplicates {primary_column}={key!r}.")
                    primary_ids.add(key)

                if name == "menu":
                    restaurant_id, food_id = record["r_id"], record["f_id"]
                    bad_restaurant = restaurant_id not in reference_ids["restaurant"]
                    bad_food = food_id not in reference_ids["food"]
                    missing_restaurant += int(bad_restaurant)
                    missing_food += int(bad_food)

                writer.writerow(values)
                rows += 1

    if primary_column:
        reference_ids[name] = primary_ids
    return {
        "rows": rows,
        "normalized_cells": normalized_cells,
        "menu_rows_missing_restaurant": missing_restaurant,
        "menu_rows_missing_food": missing_food,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=PROJECT_ROOT / "data" / "source")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "data" / "processed")
    parser.add_argument("--overwrite", action="store_true", help="replace generated output files with the same names")
    args = parser.parse_args()
    input_dir = args.input_dir.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    if input_dir == output_dir:
        parser.error("--output-dir must differ from --input-dir so source files are never overwritten.")

    try:
        output_paths = [output_dir / f"{name}.csv" for name in HEADERS]
        report_path = output_dir / "data_quality_report.json"
        existing = [path for path in [*output_paths, report_path] if path.exists()]
        if existing and not args.overwrite:
            raise FileExistsError(
                "Generated output already exists: "
                + ", ".join(str(path) for path in existing)
                + ". Use --overwrite only to replace these generated files."
            )

        reference_ids: dict[str, set[str]] = {"food": set(), "restaurant": set()}
        file_report = {}
        for name in HEADERS:
            stats = clean_file(
                name,
                input_dir / f"{name}.csv",
                output_dir / f"{name}.csv",
                overwrite=args.overwrite,
                reference_ids=reference_ids,
            )
            file_report[f"{name}.csv"] = stats

        report = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "input_directory": str(input_dir),
            "output_directory": str(output_dir),
            "source_files_modified": False,
            "menu_rows_preserved_for_audit": True,
            "files": file_report,
        }
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        total_rows = sum(item["rows"] for item in file_report.values())
        normalized = sum(item["normalized_cells"] for item in file_report.values())
        menu = file_report["menu.csv"]
        print(f"Cleaned {len(file_report)} CSV files: {total_rows:,} rows; {normalized:,} cells standardized.")
        print(
            "Menu reference review: "
            f"missing restaurant={menu['menu_rows_missing_restaurant']:,}, "
            f"missing food={menu['menu_rows_missing_food']:,}. All source menu rows were kept."
        )
        print(f"Quality report: {report_path}")
        print(f"Original input files were not changed: {input_dir}")
        return 0
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        print(f"Data preparation stopped: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
