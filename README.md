# Zomato AI Data Engineering

A local learning project that stores source datasets in MinIO, stages them in PostgreSQL, and builds typed warehouse tables for analysis. Source CSVs and credentials are kept out of Git; the repository contains code, documentation, and a generated analytics overview.

## Set up on a new computer

1. Install Docker Desktop with the WSL 2 backend, Python, and PostgreSQL.
2. Clone this repository and open PowerShell in its folder.
3. Create your private settings file and enter your own MinIO and PostgreSQL credentials:

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

   Keep `.env` private. The repository ignores it.
4. Install Python dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
5. Start MinIO and create the expected buckets:

   ```powershell
   docker compose up -d
   .\.venv\Scripts\python.exe scripts\initialize_minio_buckets.py
   ```

   MinIO stores data in the named Docker volume `zomato_minio_data` so it persists when the container restarts. This Compose file exposes the console at `http://localhost:9001` and the S3 endpoint at `http://localhost:9000`.
6. Make sure PostgreSQL is running and the `zomato_dw` database contains the staging and typed tables described in [the warehouse schema notes](docs/warehouse-schema.md). The source CSV dataset is not included here; place it in MinIO's `processed` bucket using the object names expected by `scripts/load_zomato_staging.py`.

> If this computer already has the older `zomato-minio` container running, it uses the same ports and Docker volume as Compose. Do not start a second MinIO against that volume at the same time. Keep using the running service or stop it before switching to Compose.

## Check MinIO

```powershell
.\.venv\Scripts\python.exe scripts\verify_minio_connection.py
```

This read-only check confirms access to the `raw`, `processed`, and `archive` buckets.

## Preview and apply data refreshes

Staging refresh defaults to a read-only preview:

```powershell
.\.venv\Scripts\python.exe scripts\load_zomato_staging.py
```

When you intend to replace the seven project staging tables with the processed MinIO data, add `--apply`:

```powershell
.\.venv\Scripts\python.exe scripts\load_zomato_staging.py --apply
```

This replaces rows only in the seven `stg_*` tables, in one transaction. It leaves MinIO objects and the older `dim_*` / `fact_*` tables alone. Menu records with missing restaurant or food IDs are excluded and counted in an audit log.

The typed warehouse refresh also defaults to a read-only preview:

```powershell
.\.venv\Scripts\python.exe scripts\refresh_zomato_warehouse.py
```

To apply changes, use `--apply`. It replaces rows only in the seven project-owned `zomato_*` tables, in a transaction; it does not target staging, MinIO, or legacy tables.

## Refresh the dashboard

```powershell
.\.venv\Scripts\python.exe scripts\refresh_zomato_dashboard.py
```

This reads PostgreSQL in read-only mode and updates `outputs\zomato-dashboard.html`. Run it again after a warehouse refresh to see the latest order totals, monthly delivered sales, status counts, and review average.

## Project notes

- See [the data quality report](docs/data-quality-report.md) for the recorded 273 menu-to-restaurant mismatches. They remain in source storage and are excluded downstream.
- See [read-only starter queries](sql/analytics_starter.sql) for initial analysis.
- User email/password and review comments are excluded from the typed analytics model.
- Do not add source data, `.env`, `.venv`, local reports, or editor settings to Git.
