# aws.py
#
# Central boto3 / AWS helpers, shared by llm.py (Bedrock), ingest.py, and
# escalation.py (S3 mirroring). Everything here is optional and fails safe:
#   - boto3 is imported lazily, so the app runs fine without it installed.
#   - AWS features activate only when the relevant env vars are set.
#   - Every network call swallows errors and returns a status flag, so the
#     local prototype behavior is never broken by an AWS misconfiguration.

import os
from functools import lru_cache


def aws_region() -> str:
    return os.getenv("AWS_REGION", "us-west-2")


def boto3_available() -> bool:
    """True if boto3 can be imported in this environment."""
    try:
        import boto3  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


@lru_cache(maxsize=8)
def get_client(service: str, region: str = None):
    """Return a cached boto3 client for the given service.

    Raises RuntimeError if boto3 is unavailable so callers can handle it; use
    boto3_available() first when you want a silent no-op instead.
    """
    try:
        import boto3
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("boto3 is not installed. Run: pip install boto3") from e
    return boto3.client(service, region_name=region or aws_region())


# ---------------------------------------------------------------------------
# S3 mirroring (optional)
# ---------------------------------------------------------------------------

def s3_bucket() -> str:
    return os.getenv("AWS_S3_BUCKET", "").strip()


def s3_prefix() -> str:
    return os.getenv("AWS_S3_PREFIX", "student-hiring").strip().strip("/")


def s3_enabled() -> bool:
    """True only when an S3 bucket is configured and boto3 is importable."""
    return bool(s3_bucket()) and boto3_available()


def upload_file(local_path, subkey: str) -> bool:
    """Best-effort upload of a local file to s3://<bucket>/<prefix>/<subkey>.

    Returns True on success, False if S3 isn't configured or the call fails.
    Never raises, so it is safe to call from request/UI code paths.
    """
    if not s3_enabled():
        return False
    try:
        key = f"{s3_prefix()}/{subkey.lstrip('/')}"
        get_client("s3").upload_file(str(local_path), s3_bucket(), key)
        return True
    except Exception:  # noqa: BLE001
        return False


def s3_status() -> dict:
    """Small summary for diagnostics / admin display."""
    return {
        "boto3": boto3_available(),
        "bucket": s3_bucket() or None,
        "prefix": s3_prefix(),
        "region": aws_region(),
        "enabled": s3_enabled(),
    }
