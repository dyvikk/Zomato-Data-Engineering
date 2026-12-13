"""Configuration loader for MinIO object storage settings."""

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _require_env(name: str) -> str:
    """Return a non-empty environment variable or raise a ValueError."""
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


@dataclass(frozen=True)
class MinIOConfig:
    """Connection and bucket settings for the MinIO S3-compatible service."""

    endpoint_url: str
    access_key: str
    secret_key: str
    region: str
    bucket_raw: str
    bucket_processed: str
    bucket_archive: str

    @property
    def required_buckets(self) -> tuple[str, ...]:
        """Return all expected lakehouse buckets in lifecycle order."""
        return (self.bucket_raw, self.bucket_processed, self.bucket_archive)


def load_minio_config(env_path: Path | None = None) -> MinIOConfig:
    """Load MinIO configuration from .env and process environment variables."""
    dotenv_path = env_path if env_path is not None else PROJECT_ROOT / ".env"
    load_dotenv(dotenv_path=dotenv_path, override=False)

    return MinIOConfig(
        endpoint_url=_require_env("MINIO_ENDPOINT_URL"),
        access_key=_require_env("MINIO_ACCESS_KEY"),
        secret_key=_require_env("MINIO_SECRET_KEY"),
        region=os.getenv("MINIO_REGION", "us-east-1").strip() or "us-east-1",
        bucket_raw=os.getenv("MINIO_BUCKET_RAW", "raw").strip() or "raw",
        bucket_processed=(
            os.getenv("MINIO_BUCKET_PROCESSED", "processed").strip() or "processed"
        ),
        bucket_archive=os.getenv("MINIO_BUCKET_ARCHIVE", "archive").strip() or "archive",
    )
