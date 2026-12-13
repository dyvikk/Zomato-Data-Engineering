# Zomato final schema

Status: implemented and verified on 2026-12-13 in database `zomato_dw`. These are seven new `zomato_*` tables; existing `dim_*` and `fact_*` tables were not changed.

| Table | Grain and key | Rows |
|---|---|---:|
| `zomato_dim_food` | One row per food; `f_id` TEXT primary key | 371,561 |
| `zomato_dim_restaurants` | One row per restaurant; `id` BIGINT primary key | 148,541 |
| `zomato_dim_users` | One row per user; `user_id` BIGINT primary key | 100,000 |
| `zomato_dim_menu` | One row per menu-food pair; (`menu_id`, `f_id`) composite primary key | 1,179,663 |
| `zomato_fact_orders` | One row per order; `order_id` BIGINT primary key | 10,000,000 |
| `zomato_fact_order_items` | One row per order line; `order_item_id` BIGINT primary key | 22,998,179 |
| `zomato_fact_reviews` | One row per review; `review_id` BIGINT primary key | 300,000 |

Typed fields include numeric prices and measures, numeric ratings, integer counts, `DATE` fields, and an order `TIMESTAMP`. Income bands and descriptive fields remain TEXT. Restaurant costs were parsed from currency-formatted staging values into NUMERIC amounts.

The 273 menu rows whose restaurant ID did not match were excluded from `zomato_dim_menu` and remain unchanged in both MinIO `raw` and `processed` buckets. All 17 primary/foreign-key constraints are validated. Post-commit row counts match expected values.

For privacy, the final user dimension omits user name, email, and password. The final review fact omits free-form comment text. The normalized menu table also omits the redundant restaurant `menu` text field.

The `stg_*` tables remain available as text-based landing tables. The original ingestion scripts were not modified or run; they still use `if_exists="replace"` and read from Downloads, so do not run them against existing tables without adapting them first.

## Repeatable refresh script

Added `scripts/refresh_zomato_warehouse.py` to the project. It refreshes the typed `zomato_*` tables from the existing `stg_*` tables inside one transaction. By default it is read-only and prints source/current row counts and menu exclusions. Only passing `--apply` refreshes the seven `zomato_*` tables; it never targets legacy `dim_*`/`fact_*` tables, MinIO objects, or staging tables. A failure rolls back the refresh.

Run from the project folder with:

```powershell
.\.venv\Scripts\python.exe scripts\refresh_zomato_warehouse.py
```

To refresh the typed tables after reviewing the dry-run output:

```powershell
.\.venv\Scripts\python.exe scripts\refresh_zomato_warehouse.py --apply
```

The password is read from `ZOMATO_PG_PASSWORD` if set; otherwise the script prompts without echoing it. The script was syntax-checked and its command help was checked. It has not been run against the database.

## Warehouse refresh dry-run (2026-12-13)

The new read-only refresh script reported that staging and typed-table row counts match for all seven outputs. It found zero unmatched menu rows in the current staging table; the 273 unmatched rows were excluded earlier, before staging, and remain in MinIO `processed` as recorded above. The dry-run made no database changes.

## MinIO-to-staging dry-run (2026-12-13)

Added `scripts/load_zomato_staging.py` and ran its read-only mode. It confirmed all seven MinIO CSV headers match their existing all-text staging tables. The menu source contains 1,179,936 rows; 1,179,663 are loadable and 273 are excluded for missing restaurant IDs (zero missing food IDs). Current staging row counts match those loadable rows. No database or MinIO objects were changed. An `--apply` run would refresh only `stg_*` tables in one transaction and append a count-only audit line after commit; it has not been run.
