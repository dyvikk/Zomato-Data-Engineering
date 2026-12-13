"""Boto3 S3 client factory and connectivity helpers for MinIO."""

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import ClientError

from src.config import MinIOConfig, load_minio_config


def create_s3_client(config: MinIOConfig | None = None) -> BaseClient:
    """Create a configured boto3 S3 client targeting the MinIO endpoint."""
    cfg = config if config is not None else load_minio_config()
    boto_config = Config(
        s3={"addressing_style": "path"},
        signature_version="s3v4",
        retries={"max_attempts": 3, "mode": "standard"},
    )
    return boto3.client(
        "s3",
        endpoint_url=cfg.endpoint_url,
        aws_access_key_id=cfg.access_key,
        aws_secret_access_key=cfg.secret_key,
        region_name=cfg.region,
        config=boto_config,
    )


def list_bucket_names(client: BaseClient) -> list[str]:
    """Return sorted bucket names visible to the authenticated MinIO user."""
    response = client.list_buckets()
    return sorted(bucket["Name"] for bucket in response.get("Buckets", []))


def bucket_exists(client: BaseClient, bucket_name: str) -> bool:
    """Check whether a bucket exists and is accessible."""
    try:
        client.head_bucket(Bucket=bucket_name)
        return True
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code", "")
        if error_code in {"404", "NoSuchBucket"}:
            return False
        raise


def verify_required_buckets(
    client: BaseClient,
    required_buckets: tuple[str, ...],
) -> dict[str, bool]:
    """Verify accessibility for each expected bucket without modifying state."""
    return {name: bucket_exists(client, name) for name in required_buckets}
