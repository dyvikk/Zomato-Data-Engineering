param(
    [switch]$SkipDashboard
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$initialLocation = Get-Location
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$composeFile = Join-Path $projectRoot "compose.demo.yaml"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Project Python environment not found. Create .venv and install requirements.txt first."
}

$names = @(
    "MINIO_ENDPOINT_URL", "MINIO_ACCESS_KEY", "MINIO_SECRET_KEY", "MINIO_REGION",
    "MINIO_BUCKET_RAW", "MINIO_BUCKET_PROCESSED", "MINIO_BUCKET_ARCHIVE",
    "ZOMATO_PG_HOST", "ZOMATO_PG_PORT", "ZOMATO_PG_DATABASE", "ZOMATO_PG_USER",
    "ZOMATO_PG_PASSWORD", "STREAMLIT_SERVER_ADDRESS", "STREAMLIT_SERVER_PORT"
)
$previous = @{}
foreach ($name in $names) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

function Invoke-ProjectPython {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)
    & $python @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "A demo setup step failed (exit code $LASTEXITCODE). The isolated demo containers may remain running. Stop them with: docker compose -f compose.demo.yaml down"
    }
}

try {
    Set-Location -LiteralPath $projectRoot
    $env:MINIO_ENDPOINT_URL = "http://127.0.0.1:19000"
    $env:MINIO_ACCESS_KEY = "zomato_demo"
    $env:MINIO_SECRET_KEY = "zomato_demo_local_secret"
    $env:MINIO_REGION = "us-east-1"
    $env:MINIO_BUCKET_RAW = "raw"
    $env:MINIO_BUCKET_PROCESSED = "processed"
    $env:MINIO_BUCKET_ARCHIVE = "archive"
    $env:ZOMATO_PG_HOST = "127.0.0.1"
    $env:ZOMATO_PG_PORT = "55432"
    $env:ZOMATO_PG_DATABASE = "zomato_demo"
    $env:ZOMATO_PG_USER = "postgres"
    $env:ZOMATO_PG_PASSWORD = "zomato_demo_local_password"
    $env:STREAMLIT_SERVER_ADDRESS = "127.0.0.1"
    $env:STREAMLIT_SERVER_PORT = "18501"

    Write-Host "Starting isolated demo MinIO and PostgreSQL containers..."
    & docker compose -f $composeFile up -d --wait
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose could not start the isolated demo services." }

    $minioReady = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        try {
            $null = Invoke-WebRequest -Uri "$env:MINIO_ENDPOINT_URL/minio/health/live" -TimeoutSec 2
            $minioReady = $true
            break
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $minioReady) { throw "The isolated demo MinIO service did not become ready." }

    Invoke-ProjectPython -Arguments @("scripts\initialize_minio_buckets.py")
    Invoke-ProjectPython -Arguments @(
        "scripts\upload_minio_csvs.py", "--directory", "examples\demo\source",
        "--bucket", "raw", "--prefix", "zomato data set/", "--apply", "--overwrite"
    )
    Invoke-ProjectPython -Arguments @(
        "scripts\clean_zomato_data.py",
        "--input-dir", "examples\demo\source",
        "--output-dir", "data\demo\processed",
        "--overwrite"
    )
    Invoke-ProjectPython -Arguments @(
        "scripts\upload_minio_csvs.py", "--directory", "data\demo\processed",
        "--bucket", "processed", "--prefix", "zomato data set/", "--apply", "--overwrite"
    )
    Invoke-ProjectPython -Arguments @("scripts\load_zomato_staging.py", "--apply")
    Invoke-ProjectPython -Arguments @("scripts\refresh_zomato_warehouse.py", "--apply")
    Invoke-ProjectPython -Arguments @("scripts\verify_warehouse.py")

    if (-not $SkipDashboard) {
        Write-Host "Starting the interactive dashboard at http://127.0.0.1:18501"
        Write-Host "Press Ctrl+C in this window to stop Streamlit. Demo database data persists in its separate Docker volume."
        & $python -m streamlit run streamlit_app.py --server.headless=true --server.address 127.0.0.1 --server.port 18501
        if ($LASTEXITCODE -ne 0) { throw "Streamlit exited with code $LASTEXITCODE." }
    }
} finally {
    foreach ($name in $names) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], "Process")
    }
    Set-Location -LiteralPath $initialLocation.Path
}
