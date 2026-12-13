"""Smoke test to verify boto3 connectivity and bucket availability in MinIO."""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_minio_config
from src.storage.minio_client import (
    create_s3_client,
    list_bucket_names,
    verify_required_buckets,
)


def main() -> int:
    """Run read-only connectivity and bucket checks against MinIO."""
    config = load_minio_config()
    client = create_s3_client(config)

    buckets = list_bucket_names(client)
    status_by_bucket = verify_required_buckets(client, config.required_buckets)

    print(f"Connected to MinIO endpoint: {config.endpoint_url}")
    print(f"Visible buckets: {buckets}")
    for bucket_name, exists in status_by_bucket.items():
        state = "OK" if exists else "MISSING"
        print(f"  - {bucket_name}: {state}")

    if not all(status_by_bucket.values()):
        print("Error: one or more required buckets are missing.", file=sys.stderr)
        return 1

    print("MinIO boto3 verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
