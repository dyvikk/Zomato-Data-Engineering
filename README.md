# Zomato AI Data Engineering

A local batch data engineering project that moves cleaned Zomato CSV data from MinIO into a typed PostgreSQL warehouse, then exposes read-only SQL analysis and a refreshable dashboard.

> This repository contains code and documentation only. The source dataset, MinIO objects, and PostgreSQL database are not included.

## Architecture

![Workflow diagram showing source CSVs flowing through MinIO, PostgreSQL staging and typed warehouse tables, then into read-only analytics and dashboards. It also shows the external cleaning step and how unmatched menu rows are handled.](outputs/zomato-workflow.png)

The repository does not include the raw-to-processed cleaning job. It expects the cleaned CSV objects to be present in MinIO's `processed` bucket.

## Dataset source and credit

The Zomato dataset used for this project was supplied in this [Google Drive folder](https://drive.google.com/drive/folders/1_dwsOGOMeiklN4Xi6_wAJoQ7-OuKLnQM). The CSV files are kept outside this repository because of their size. Please follow the dataset's original license and sharing terms when downloading or redistributing it.

## What is included

- MinIO setup with Docker Compose, a named persistent volume, and an idempotent bucket initializer.
- A staging loader with a read-only preview by default. Applying it replaces rows only in the seven `stg_*` tables, within one transaction.
- A typed warehouse refresh with a read-only preview by default. Applying it replaces rows only in the seven project-owned `zomato_*` tables, within one transaction.
- A read-only warehouse verifier for row counts, primary and foreign keys, and the typed model's privacy rules.
- Read-only analytics queries and a script that regenerates the dashboard from PostgreSQL.
- Data quality and warehouse design notes.

## Current data snapshot

The local warehouse was verified on 2026-12-13. It contains 10 million orders, including 9,150,122 delivered orders. Delivered sales total ₹4,418,169,887, and the average delivered order is ₹482.85. The dashboard summarizes January 2024 through June 2026.

The processed menu data contains 273 rows whose restaurant ID has no match. Those rows remain in MinIO `raw` and `processed` and are excluded from the warehouse. User email, password, and free-text review comments are excluded from the typed analytics model. See [the data quality report](docs/data-quality-report.md) and [warehouse schema notes](docs/warehouse-schema.md).

## Requirements

- Windows with Docker Desktop using the WSL 2 backend, or another Docker Compose environment.
- Python 3.14 or a compatible Python version for the dependencies in `requirements.txt`.
- PostgreSQL and a `zomato_dw` database. The project table definitions are in [`sql/bootstrap.sql`](sql/bootstrap.sql).
- The cleaned CSV dataset, provided separately and placed in MinIO `processed` using the object names expected by `scripts/load_zomato_staging.py`.

The repository does not include the source dataset or a PostgreSQL database. You need to create the `zomato_dw` database separately; `sql/bootstrap.sql` creates the seven staging and seven typed project tables inside it. It only creates missing tables and does not change existing tables.

## Local setup

From PowerShell in the cloned project folder:

1. Create the local settings file and fill in your own MinIO and PostgreSQL values:

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

   Keep `.env` private. It is excluded by `.gitignore`.

2. Create the project tables in the existing `zomato_dw` database:

   ```powershell
   psql -h localhost -U postgres -d zomato_dw -v ON_ERROR_STOP=1 -f sql/bootstrap.sql
   ```

   Replace the host, user, or database in this command if your PostgreSQL settings differ. If `zomato_dw` does not exist yet, create it first in pgAdmin or with PostgreSQL's `createdb` command. The bootstrap script does not create databases or modify unrelated tables.

3. Create the Python environment and install dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

4. Start MinIO and make sure the required buckets exist:

   ```powershell
   docker compose up -d
   .\.venv\Scripts\python.exe scripts\initialize_minio_buckets.py
   ```

   MinIO data persists in the Docker volume `zomato_minio_data`. The console is at `http://localhost:9001`; the S3 endpoint is `http://localhost:9000`.

   If you already have the original `zomato-minio` container running on this computer, do not start another MinIO instance against the same volume. Continue using the running service or stop it before switching to Compose.

5. Confirm MinIO access:

   ```powershell
   .\.venv\Scripts\python.exe scripts\verify_minio_connection.py
   ```

   PostgreSQL scripts read `ZOMATO_PG_*` values from `.env`. They prompt for the database password if `ZOMATO_PG_PASSWORD` is blank.

## Run the pipeline

The default staging command is a read-only preview. It checks the processed CSV objects, headers, row counts, and menu ID mismatches without changing MinIO or PostgreSQL:

```powershell
.\.venv\Scripts\python.exe scripts\load_zomato_staging.py
```

After reviewing the preview, apply the staging refresh only when you intend to replace rows in the seven `stg_*` tables:

```powershell
.\.venv\Scripts\python.exe scripts\load_zomato_staging.py --apply
```

The typed warehouse refresh also defaults to a read-only preview:

```powershell
.\.venv\Scripts\python.exe scripts\refresh_zomato_warehouse.py
```

To refresh the seven `zomato_*` tables from staging, explicitly add `--apply`:

```powershell
.\.venv\Scripts\python.exe scripts\refresh_zomato_warehouse.py --apply
```

Both apply operations run transactionally and roll back on error. They do not target the legacy `dim_*` / `fact_*` tables.

After both refreshes, check the pipeline output with the read-only verifier:

```powershell
.\.venv\Scripts\python.exe scripts\verify_warehouse.py
```

It compares all seven staging and typed table counts, checks primary-key uniqueness and warehouse relationships, and confirms user identifiers and review comments are absent from the typed analytics tables. It exits with status `1` if a check fails and does not modify database rows.

## Analytics and dashboard

Run the SQL in [`sql/analytics_starter.sql`](sql/analytics_starter.sql) against the typed warehouse for read-only analysis.

### Dashboard preview

The preview below shows the project’s order and sales metrics, monthly delivered sales, order status breakdown, and average review rating. It is a static screenshot of the HTML dashboard generated from the local warehouse snapshot dated 2026-12-13; it lets visitors preview the results without installing the project. The Streamlit dashboard below reads current aggregate data from PostgreSQL when run locally.

![Zomato analytics dashboard showing order totals, delivered sales, monthly sales, order statuses, and average review rating](outputs/linkedin-dashboard.png)

The project also includes an interactive Streamlit dashboard. It reads aggregated data from PostgreSQL in read-only mode and does not replace the generated HTML dashboard. Start it from PowerShell:

```powershell
\.venv\Scripts\python.exe -m pip install -r requirements.txt
\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

Streamlit opens the dashboard in your browser. If `ZOMATO_PG_PASSWORD` is blank in `.env`, enter the PostgreSQL password in the dashboard sidebar. Choose a date range, review order and sales charts, and use **Refresh data** after a warehouse refresh. Results are cached for up to five minutes unless refreshed manually.

Regenerate [`outputs/zomato-dashboard.html`](outputs/zomato-dashboard.html) from current database values with:

```powershell
.\.venv\Scripts\python.exe scripts\refresh_zomato_dashboard.py
```

The dashboard script opens PostgreSQL in read-only mode. Run it again after a warehouse refresh; the page is a generated snapshot and does not update by itself.

## Repository layout

```text
compose.yaml                 MinIO service and persistent volume
scripts/                     MinIO, staging, warehouse, verification, and dashboard commands
src/                         MinIO client and configuration helpers
sql/bootstrap.sql            Creates missing staging and typed project tables
sql/analytics_starter.sql    Read-only analysis queries
docs/                         Data quality and warehouse notes
outputs/                      Generated dashboard snapshot
streamlit_app.py               Interactive read-only PostgreSQL dashboard
```

## Data and credentials

- Do not commit `.env`, `.venv`, source CSVs, local reports, or editor settings.
- The source dataset is not distributed by this repository. Obtain and use it in accordance with its license and terms.
- The dashboard contains aggregate metrics; it does not include user contact details or review comments.
- `.env.example` contains placeholders only. Never put real credentials in it.

## What I learned

- How to organize a local data lake and warehouse flow with MinIO, Docker Compose, and PostgreSQL.
- Why staging raw values before converting them into typed warehouse tables makes data issues easier to catch.
- How to preserve source data, record unmatched IDs, and exclude invalid relationships from downstream analysis.
- How to make refreshes transactional and verify table counts, keys, and relationships with read-only checks.
