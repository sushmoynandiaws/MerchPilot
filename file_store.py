"""Only expose short-lived download links after the caller's record access checks."""

import base64
import hashlib
import os
import secrets
from functools import lru_cache

TYPES = {"attachment": ("application/pdf", "pdf"), "photo": ("image/jpeg", "jpg")}


@lru_cache
def client():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=os.environ["AWS_ENDPOINT_URL_S3"],
        region_name=os.environ["AWS_REGION"],
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=5,
            read_timeout=15,
            retries={"max_attempts": 2},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def store(body):
    if not (bucket := os.getenv("ERP_BUCKET")):
        return body
    row = dict(body)
    for field, (mime, suffix) in TYPES.items():
        if not (value := row.get(field)):
            continue
        prefix = f"data:{mime};base64,"
        if not isinstance(value, str) or not value.startswith(prefix):
            raise ValueError("Invalid attachment")
        raw = base64.b64decode(value[len(prefix) :], validate=True)
        key = f"records/{hashlib.sha256(raw).hexdigest()}.{suffix}"
        try:
            client().put_object(
                Bucket=bucket,
                Key=key,
                Body=raw,
                ContentType=mime,
                CacheControl="private, no-store",
            )
        except Exception:  # noqa: BLE001 - keep storage errors and credentials private
            raise RuntimeError("File storage unavailable. Retry the upload.") from None
        row[field] = {"object": key}
    return row


def links(body):
    row = dict(body)
    for field in TYPES:
        if isinstance(ref := row.get(field), dict) and "object" in ref:
            row[field] = client().generate_presigned_url(
                "get_object",
                Params={"Bucket": os.environ["ERP_BUCKET"], "Key": ref["object"]},
                ExpiresIn=1800,
            )
    return row


def check():
    import httpx

    bucket = os.environ["ERP_BUCKET"]
    key = "checks/" + secrets.token_hex(16)
    sample = secrets.token_bytes(32)
    s3 = client()
    s3.put_object(Bucket=bucket, Key=key, Body=sample)
    try:
        url = links({"attachment": {"object": key}})["attachment"]
        if (
            httpx.get(url, timeout=10).content != sample
            or httpx.get(url.split("?")[0], timeout=10).is_success
        ):
            raise RuntimeError("Storage read failed")
    finally:
        s3.delete_object(Bucket=bucket, Key=key)
