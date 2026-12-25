# Zomato Data Engineering

A local batch data engineering project that moves cleaned Zomato CSV data from MinIO into a typed PostgreSQL warehouse, then exposes read-only SQL analysis and a refreshable dashboard.

> The full source dataset, MinIO objects, and PostgreSQL database are not included. A small synthetic dataset is checked in for the reproducible demo.


> **Project scope:** This version demonstrates a local batch data pipeline and analytics. It does not include a hosted cloud deployment or an AI/LLM feature.

## Client summary

**Warehouse snapshot verified 2026-12-13 · Dashboard period: January 2024–June 2026 · Currency: INR**

[Open the dashboard snapshot](outputs/zomato-dashboard.html) (generated from the local warehouse; the repository does not host a live dashboard).

![Zomato analytics dashboard with order volume, delivered sales, monthly sales, order status, and average review rating](outputs/linkedin-dashboard.png)

### Three findings and recommended actions

| Finding | What it means | Recommended action |
|---|---|---|
| **Delivered sales total ₹4.42B.** The warehouse contains 10.0M orders, of which 9.15M (91.5%) were delivered; average delivered order value is ₹482.85. | Delivered orders account for most recorded order activity. | Track delivered order count and average order value by month, city, and cuisine to identify where sales growth is coming from and where it is slowing. |
| **Monthly delivered sales rose over the dashboard period.** Sales increased from ₹84.3M in Jan 2024 to ₹205.6M in Jun 2026, with a peak of ₹214.8M in May 2026. | The overall series is substantially higher at the end of the period, with a small pullback in the latest month. The data alone does not explain why. | Compare city and cuisine contributions and check seasonal patterns before setting targets or attributing the increase to a specific change. |
| **8.5% of orders were cancelled or refunded.** This includes 599,251 cancelled and 250,627 refunded orders. | Roughly 1 in 12 recorded orders did not end as delivered. | Break these orders down by month, city, and restaurant, then prioritize the largest contributors for an operational review. |

*Findings are descriptive of the verified warehouse snapshot; they do not establish causes. User contact details and free-text review comments are excluded from the analytics model.*

## Architecture

![Workflow diagram showing source CSVs flowing through MinIO, local cleaning, PostgreSQL staging and typed warehouse tables, then into read-only analytics and dashboards. It also shows how unmatched menu rows are handled.](outputs/zomato-workflow.png)

The repository includes a cleaner for the expected seven-file CSV layout. It writes standardized copies, keeps every row for audit, and leaves original input files and MinIO `raw` objects unchanged.

## Dataset source and credit

The Zomato dataset used for this project was supplied in this [Google Drive folder](https://drive.google.com/drive/folders/1_dwsOGOMeiklN4Xi6_wAJoQ7-OuKLnQM). The CSV files are kept outside this repository because of their size. Access depends on the folder's Google Drive sharing settings; make sure the intended audience can open it. Please follow the dataset's original license and sharing terms when downloading or redistributing it.

## What is included

- MinIO setup with Docker Compose, a named persistent volume, and an idempotent bucket initializer.
- A staging loader with a read-only preview by default. Applying it replaces rows only in the seven `stg_*` tables, within one transaction.
- A typed warehouse refresh with a read-only preview by default. Applying it replaces rows only in the seven project-owned `zomato_*` tables, within one transaction.
- A read-only warehouse verifier for row counts, primary and foreign keys, and the typed model's privacy rules.
- A CSV cleaning step and preview-first MinIO uploader, with a small synthetic end-to-end demo.
- GitHub Actions checks that compile the Python code and exercise the synthetic dataset cleaner.
- Read-only analytics queries and a script that regenerates the dashboard from PostgreSQL.
- Data quality and warehouse design notes.

## Current data snapshot

The local warehouse was verified on 2026-12-13. It contains 10 million orders, including 9,150,122 delivered orders. Delivered sales total ₹4,418,169,887, and the average delivered order is ₹482.85. The dashboard summarizes January 2024 through June 2026.

The processed menu data contains 273 rows whose restaurant ID has no match. Those rows remain in MinIO `raw` and `processed` and are excluded from the warehouse. User email, password, and free-text review comments are excluded from the typed analytics model. See [the data quality report](docs/data-quality-report.md) and [warehouse schema notes](docs/warehouse-schema.md).

## Requirements

- Windows with Docker Desktop using the WSL 2 backend, or another Docker Compose environment.
- Python 3.14 or a compatible Python version for the dependencies in `requirements.txt`.
- For the full dataset: PostgreSQL and a `zomato_dw` database. The project table definitions are in [`sql/bootstrap.sql`](sql/bootstrap.sql).
- For the full dataset: the CSV source files, provided separately. A small synthetic dataset is included for the self-contained demo below.

The repository does not include the source dataset or a PostgreSQL database. You need to create the `zomato_dw` database separately; `sql/bootstrap.sql` creates the seven staging and seven typed project tables inside it. It only creates missing tables and does not change existing tables.

## Run a self-contained demo

The demo uses four synthetic orders and a separate MinIO/PostgreSQL stack. It does not use your full dataset, your `.env` settings, or your existing PostgreSQL database. The demo containers use their own local-only ports (`19000`, `19001`, and `55432`) and named volumes.

From a fresh clone, create the Python environment, install dependencies, and start Docker Desktop:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Then run this from PowerShell in the project folder:

```powershell
.\scripts\run_demo.ps1
```

The script cleans the checked-in sample CSVs, uploads them to isolated MinIO buckets, loads the separate `zomato_demo` database, verifies the warehouse, then starts Streamlit at [http://127.0.0.1:18501](http://127.0.0.1:18501). The sample includes one menu row with an unknown restaurant ID so the pipeline's data-quality handling is visible. The verifier checks all 14 tables and 28 warehouse conditions; a successful run ends with `Verification passed: 28 checks`.

### What the demo shows

The sample has 20 source rows across seven CSVs. One unmatched menu row is retained in the cleaned data and excluded from the warehouse, leaving 19 loaded rows. The dashboard should show four orders, two delivered orders, ₹854 in delivered sales, a ₹427 average delivered order, and a 4.00 average review rating. Its date filter covers January 2025, and its charts show order status, monthly sales, and top cities. The full-dataset dashboard preview is shown [below](#dashboard-preview); the demo dashboard uses these sample metrics.

Press **Ctrl+C** to stop Streamlit. To stop only the demo containers while keeping their demo data, run:

```powershell
docker compose -f compose.demo.yaml down
```

These containers and volumes are separate from the regular MinIO Compose stack and from PostgreSQL on port `5432`.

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

### Prepare the full dataset

Download the seven CSV files from the [dataset folder](https://drive.google.com/drive/folders/1_dwsOGOMeiklN4Xi6_wAJoQ7-OuKLnQM) into `data/source/`, using the filenames `food.csv`, `restaurant.csv`, `menu.csv`, `users.csv`, `reviews.csv`, `orders.csv`, and `order_items.csv`. Upload the originals to MinIO `raw` with a read-only preview first:

```powershell
.\.venv\Scripts\python.exe scripts\upload_minio_csvs.py --directory data\source --bucket raw
```

When the preview is correct, add `--apply` to upload. Then create cleaned copies and a data quality report:

```powershell
.\.venv\Scripts\python.exe scripts\clean_zomato_data.py
```

The cleaner checks the expected headers and row shape, trims whitespace, turns common missing-value markers (`--`, `null`, `none`, `n/a`, and `na`) into empty fields, and reports unmatched menu IDs. It writes to `data/processed/` and does not edit the input files or remove mismatched menu rows. Upload the cleaned copies to MinIO `processed`, again previewing first:

```powershell
.\.venv\Scripts\python.exe scripts\upload_minio_csvs.py --directory data\processed --bucket processed
```

When the preview is correct, add `--apply` to each command to upload. If any destination object already exists, the script stops without replacing it. Add `--overwrite` only when replacing those exact dataset objects is intentional. This uploader changes only the named MinIO objects; it does not delete source files.

### Load and verify the warehouse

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

The [HTML dashboard snapshot](outputs/zomato-dashboard.html) and its preview are shown in the client summary above. The interactive Streamlit dashboard below reads current aggregate data from PostgreSQL when run locally.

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
compose.demo.yaml            Separate local demo MinIO and PostgreSQL services
scripts/                     MinIO, staging, warehouse, verification, and dashboard commands
scripts/run_demo.ps1          Reproducible synthetic end-to-end demo
scripts/clean_zomato_data.py  Non-destructive CSV cleaning and data quality report
scripts/upload_minio_csvs.py  Preview-first upload of CSV files to MinIO
tests/                        Automated regression check for the synthetic demo dataset
.github/workflows/ci.yml      Python compile and demo dataset checks on pushes and pull requests
src/                         MinIO client and configuration helpers
sql/bootstrap.sql            Creates missing staging and typed project tables
sql/analytics_starter.sql    Read-only analysis queries
docs/                         Data quality and warehouse notes
examples/demo/source/         Small synthetic CSV dataset
outputs/                      Generated dashboard snapshot
streamlit_app.py               Interactive read-only PostgreSQL dashboard
```

## Data and credentials

- Do not commit `.env`, `.venv`, source CSVs, local reports, or editor settings.
- The full source dataset is not distributed by this repository. Obtain and use it in accordance with its license and terms; the synthetic demo files are included for reproducibility.
- The dashboard contains aggregate metrics; it does not include user contact details or review comments.
- `.env.example` contains placeholders only. Never put real credentials in it.

## What I learned

- How to organize a local data lake and warehouse flow with MinIO, Docker Compose, and PostgreSQL.
- Why staging raw values before converting them into typed warehouse tables makes data issues easier to catch.
- How to preserve source data, record unmatched IDs, and exclude invalid relationships from downstream analysis.
- How to make refreshes transactional and verify table counts, keys, and relationships with read-only checks.
