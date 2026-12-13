# Warehouse schema notes

The typed Zomato warehouse was verified locally on 2026-12-13 in the `zomato_dw` database. It consists of seven project-owned `zomato_*` tables. The accompanying [`sql/bootstrap.sql`](../sql/bootstrap.sql) creates those tables and the seven all-text staging tables used by the loaders. It creates missing tables only; it does not drop or alter existing tables.

## Typed warehouse tables

| Table | Grain and key | Verified rows |
|---|---|---:|
| `zomato_dim_food` | One row per food; `f_id` TEXT primary key | 371,561 |
| `zomato_dim_restaurants` | One row per restaurant; `id` BIGINT primary key | 148,541 |
| `zomato_dim_users` | One row per user; `user_id` BIGINT primary key | 100,000 |
| `zomato_dim_menu` | One row per menu-food pair; (`menu_id`, `f_id`) composite primary key | 1,179,663 |
| `zomato_fact_orders` | One row per order; `order_id` BIGINT primary key | 10,000,000 |
| `zomato_fact_order_items` | One row per order line; `order_item_id` BIGINT primary key | 22,998,179 |
| `zomato_fact_reviews` | One row per review; `review_id` BIGINT primary key | 300,000 |

The model uses typed numeric measures and ratings, integer counts, `DATE` values, and an order `TIMESTAMP`. Descriptive fields and income bands remain TEXT. Restaurant costs are parsed into numeric amounts.

## Quality and privacy rules

- 273 menu rows with an unmatched restaurant ID remain unchanged in MinIO `raw` and `processed`; they are excluded from staging and the typed menu table.
- Menu-to-food, orders-to-users/restaurants, order items-to-orders/restaurants/foods, and reviews-to-orders/users/restaurants references were validated.
- The typed user dimension omits user name, email, and password. The review fact omits free-text comments. The typed menu omits the redundant restaurant `menu` text field.
- All 17 primary and foreign key constraints were validated. Final row counts matched the expected loadable records.

## Refresh behavior

`scripts/load_zomato_staging.py` reads the seven cleaned CSV objects from MinIO `processed`. Its default mode is a read-only preview. Passing `--apply` refreshes only the seven `stg_*` tables in one transaction and writes a count-only local audit record after commit.

`scripts/refresh_zomato_warehouse.py` reads staging. Its default mode is a read-only preview. Passing `--apply` refreshes only the seven `zomato_*` tables in one transaction. Both operations roll back on error and leave MinIO objects and legacy `dim_*` / `fact_*` tables untouched.

The current local staging and typed table counts matched during read-only dry runs. No table data or source objects are included in this repository.
