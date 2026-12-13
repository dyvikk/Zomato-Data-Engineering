"""Create the project MinIO buckets when they are missing; never delete data."""
from __future__ import annotations

import sys
from pathlib import Path

from botocore.exceptions import ClientError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_minio_config
from src.storage.minio_client import create_s3_client, list_bucket_names


def main() -> int:
    config = load_minio_config()
    client = create_s3_client(config)
    existing = set(list_bucket_names(client))
    for name in config.required_buckets:
        if name in existing:
            print(f"Bucket already exists: {name}")
            continue
        try:
            client.create_bucket(Bucket=name)
            print(f"Created bucket: {name}")
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code not in {"BucketAlreadyExists", "BucketAlreadyOwnedByYou"}:
                raise
            print(f"Bucket already exists: {name}")

    visible = set(list_bucket_names(client))
    missing = set(config.required_buckets) - visible
    if missing:
        print("Missing required buckets: " + ", ".join(sorted(missing)), file=sys.stderr)
        return 1
    print("MinIO buckets are ready: " + ", ".join(config.required_buckets))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
