"""Upload the seven project CSV files to a MinIO bucket, previewing by default."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from botocore.exceptions import ClientError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_minio_config
from src.storage.minio_client import create_s3_client, list_bucket_names

FILES = ("food", "restaurant", "menu", "users", "reviews", "orders", "order_items")


def object_exists(client, bucket: str, key: str) -> bool:
    try:
        client.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
            return False
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=PROJECT_ROOT / "data" / "processed")
    parser.add_argument("--bucket", choices=("raw", "processed", "archive"), default="processed")
    parser.add_argument("--prefix", default="zomato data set/")
    parser.add_argument("--apply", action="store_true", help="upload files; default only checks and previews")
    parser.add_argument("--overwrite", action="store_true", help="allow replacing existing objects; requires --apply")
    args = parser.parse_args()
    if args.overwrite and not args.apply:
        parser.error("--overwrite requires --apply")

    config = load_minio_config()
    bucket = {
        "raw": config.bucket_raw,
        "processed": config.bucket_processed,
        "archive": config.bucket_archive,
    }[args.bucket]
    directory = args.directory.expanduser().resolve()
    prefix = args.prefix.strip("/") + "/" if args.prefix.strip("/") else ""
    client = create_s3_client(config)
    if bucket not in set(list_bucket_names(client)):
        raise RuntimeError(f"MinIO bucket does not exist: {bucket}")

    items = []
    for name in FILES:
        path = directory / f"{name}.csv"
        if not path.is_file():
            raise FileNotFoundError(f"Required CSV is missing: {path}")
        items.append((path, f"{prefix}{name}.csv"))

    existing = [key for _, key in items if object_exists(client, bucket, key)]
    if args.apply and existing and not args.overwrite:
        raise RuntimeError(
            "Upload stopped before changing MinIO because destination objects already exist: "
            + ", ".join(existing)
            + ". Review them and rerun with --overwrite only if replacement is intended."
        )

    for path, key in items:
        print(f"{ 'Uploading' if args.apply else 'Would upload'} {path.name} -> s3://{bucket}/{key} ({path.stat().st_size:,} bytes)")
        if args.apply:
            client.upload_file(str(path), bucket, key)
    if args.apply:
        print("Upload complete. Local CSV files were not changed.")
    else:
        print("READ-ONLY PREVIEW - no MinIO objects were changed. Add --apply to upload.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
