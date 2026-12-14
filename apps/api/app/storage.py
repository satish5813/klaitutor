"""Private object store: S3-compatible when S3_ENDPOINT is set (MinIO in Compose), else a local directory."""
from pathlib import Path

from app.config import settings


def _s3():
    import boto3

    return boto3.client("s3", endpoint_url=settings.s3_endpoint,
                        aws_access_key_id=settings.s3_access_key.get_secret_value() if settings.s3_access_key else None,
                        aws_secret_access_key=settings.s3_secret_key.get_secret_value() if settings.s3_secret_key else None)


def put(key: str, data: bytes) -> str:
    if settings.s3_endpoint:
        c = _s3()
        try:
            c.head_bucket(Bucket=settings.s3_bucket)
        except Exception:
            c.create_bucket(Bucket=settings.s3_bucket)
        c.put_object(Bucket=settings.s3_bucket, Key=key, Body=data)
    else:
        p = Path(settings.storage_dir) / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return key


def get(key: str) -> bytes:
    if settings.s3_endpoint:
        return _s3().get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read()
    return (Path(settings.storage_dir) / key).read_bytes()
