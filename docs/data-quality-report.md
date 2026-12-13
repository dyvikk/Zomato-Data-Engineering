# Zomato data quality and staging report

Checked: 2026-12-12

## MinIO data quality

The seven cleaned CSV objects in MinIO's `processed` bucket contain 1,179,936 menu rows. Of these, 273 rows have an `r_id` with no matching `restaurant.id`.

All other checked references resolved: menu-to-food; orders-to-users and restaurants; order items-to-orders, restaurants, and foods; reviews-to-orders, users, and restaurants. Primary IDs are unique in food, order_items, orders, restaurant, reviews, and users. `menu_id` repeats because it groups multiple food items; (`menu_id`, `f_id`) is unique.

## Mismatch handling

The 273 unmatched menu rows remain unchanged in both MinIO buckets. They were excluded from PostgreSQL staging and the count was recorded. For future analysis/loading, join menu rows to restaurants on `menu.r_id = restaurant.id` and record the excluded count. Do not delete the source rows.

## PostgreSQL staging load

Created and verified these **new** tables in `zomato_dw`:

| Staging table | Rows |
|---|---:|
| `stg_dim_food` | 371,561 |
| `stg_dim_restaurants` | 148,541 |
| `stg_dim_menu` | 1,179,663 |
| `stg_dim_reviews` | 300,000 |
| `stg_dim_users` | 100,000 |
| `stg_fact_orders` | 10,000,000 |
| `stg_fact_order_items` | 22,998,179 |

Post-commit checks confirmed these row counts, zero unmatched restaurant references in `stg_dim_menu`, and no `email` or `password` columns in `stg_dim_users`. Staging columns are stored as text for a safe first landing; later modeling can cast columns into appropriate types.

The initial load created only the `stg_` tables. It did not drop, replace, or write to existing tables, and it did not change MinIO objects. The project now uses `scripts/load_zomato_staging.py`: it previews changes by default, and `--apply` refreshes only the seven `stg_*` tables in one transaction. The older replacement loaders were removed from the repository.

## Final typed model created (2026-12-13)

Created seven new `zomato_*` tables in `zomato_dw` from the text-based `stg_*` tables. All committed row counts were rechecked after commit and matched expectations. All 17 primary/foreign-key constraints are validated. No pre-existing tables were updated, dropped, or replaced.

The 273 unmatched menu rows remain in MinIO `raw` and `processed` but are absent from `zomato_dim_menu`. Final analytical users omit name/email/password, and final reviews omit free-form comments. For typed table grains, keys, and row counts, see [warehouse schema notes](warehouse-schema.md).
