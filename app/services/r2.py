import logging
import boto3
from botocore.exceptions import ClientError
from app.config import settings

logger = logging.getLogger(__name__)


def get_r2_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint_url,
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key,
        region_name="auto",
    )


def upload_file(key: str, data: bytes, content_type: str) -> None:
    client = get_r2_client()
    client.put_object(
        Bucket=settings.r2_bucket_name,
        Key=key,
        Body=data,
        ContentType=content_type,
        CacheControl="public, max-age=31536000, immutable",
    )


def delete_file(key: str) -> None:
    client = get_r2_client()
    try:
        client.delete_object(Bucket=settings.r2_bucket_name, Key=key)
    except ClientError as e:
        logger.error(f"Error deleting {key}: {e}")
        raise


def get_object(key: str) -> tuple[bytes, dict]:
    """Returns (body, metadata including ETag)."""
    client = get_r2_client()
    response = client.get_object(Bucket=settings.r2_bucket_name, Key=key)
    body = response["Body"].read()
    etag = response.get("ETag", "").strip('"')
    return body, {"etag": etag}


def put_metadata(key: str, data: bytes) -> str:
    """Upload metadata JSON, return new ETag."""
    client = get_r2_client()
    response = client.put_object(
        Bucket=settings.r2_bucket_name,
        Key=key,
        Body=data,
        ContentType="application/json",
    )
    return response.get("ETag", "").strip('"')


def list_objects(prefix: str = "images/") -> list[dict]:
    """List all objects in the bucket with the given prefix (paginated)."""
    client = get_r2_client()
    paginator = client.get_paginator("list_objects_v2")
    objects = []
    for page in paginator.paginate(Bucket=settings.r2_bucket_name, Prefix=prefix):
        for obj in page.get("Contents", []):
            objects.append({
                "key": obj["Key"],
                "size": obj["Size"],
                "last_modified": obj["LastModified"].isoformat(),
            })
    return objects
