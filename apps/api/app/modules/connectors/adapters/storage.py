from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Protocol

from app.core.config import get_settings
from app.core.secrets import resolve_secret


class ArtifactStore(Protocol):
    def put_text(self, key: str, content: str) -> tuple[str, str]: ...
    def get_text(self, key: str) -> str: ...
    def put_bytes(self, key: str, content: bytes, content_type: str = "application/octet-stream") -> tuple[str, str]: ...
    def get_bytes(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...


def _sanitize_key(key: str) -> str:
    clean = (key or "").strip().lstrip("/")
    if not clean or ".." in Path(clean).parts or "\x00" in clean:
        raise ValueError(f"Invalid object key path: '{key}'.")
    return clean


class LocalArtifactStore:
    """Local dev snapshot store (mirrors S3 object key layout)."""

    def __init__(self, base_dir: str | None = None) -> None:
        self.root = Path(base_dir or get_settings().storage_local_dir)
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve_target(self, key: str) -> tuple[str, Path]:
        safe_key = _sanitize_key(key)
        target = (self.root / safe_key).resolve()
        if not str(target).startswith(str(self.root.resolve())):
            raise ValueError("Invalid object key path.")
        return safe_key, target

    def put_bytes(self, key: str, content: bytes, content_type: str = "application/octet-stream") -> tuple[str, str]:
        safe_key, target = self._resolve_target(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        digest = "sha256:" + hashlib.sha256(content).hexdigest()
        return safe_key, digest

    def get_bytes(self, key: str) -> bytes:
        _, target = self._resolve_target(key)
        return target.read_bytes()

    def put_text(self, key: str, content: str) -> tuple[str, str]:
        return self.put_bytes(key, content.encode("utf-8"), content_type="text/plain; charset=utf-8")

    def get_text(self, key: str) -> str:
        return self.get_bytes(key).decode("utf-8")

    def exists(self, key: str) -> bool:
        try:
            _, target = self._resolve_target(key)
        except ValueError:
            return False
        return target.exists()


class S3ArtifactStore:
    """S3-compatible artifact store (AWS S3, MinIO, SeaweedFS, GCS S3 interop)."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None = None,
        region: str = "us-east-1",
        access_key: str | None = None,
        secret_key: str | None = None,
        client: Any | None = None,
    ) -> None:
        if not bucket:
            raise ValueError("S3_BUCKET must be configured when STORAGE_BACKEND=s3.")
        self.bucket = bucket
        self.endpoint_url = endpoint_url or None
        self.region = region
        if client is not None:
            self._client = client
        else:
            try:
                import boto3  # type: ignore[import-untyped]
            except ImportError as exc:
                raise RuntimeError(
                    "STORAGE_BACKEND=s3 requires optional dependency 'boto3'. "
                    "Install with: pip install 'apila-api[s3]' or pip install boto3"
                ) from exc
            kwargs: dict[str, Any] = {"region_name": region}
            if self.endpoint_url:
                kwargs["endpoint_url"] = self.endpoint_url
            if access_key and secret_key:
                kwargs["aws_access_key_id"] = access_key
                kwargs["aws_secret_access_key"] = secret_key
            self._client = boto3.client("s3", **kwargs)

    def put_bytes(self, key: str, content: bytes, content_type: str = "application/octet-stream") -> tuple[str, str]:
        safe_key = _sanitize_key(key)
        digest = "sha256:" + hashlib.sha256(content).hexdigest()
        self._client.put_object(
            Bucket=self.bucket,
            Key=safe_key,
            Body=content,
            ContentType=content_type,
            Metadata={"sha256": digest},
        )
        return safe_key, digest

    def get_bytes(self, key: str) -> bytes:
        safe_key = _sanitize_key(key)
        resp = self._client.get_object(Bucket=self.bucket, Key=safe_key)
        body = resp["Body"].read()
        return body if isinstance(body, (bytes, bytearray)) else str(body).encode("utf-8")

    def put_text(self, key: str, content: str) -> tuple[str, str]:
        return self.put_bytes(key, content.encode("utf-8"), content_type="text/plain; charset=utf-8")

    def get_text(self, key: str) -> str:
        return self.get_bytes(key).decode("utf-8")

    def exists(self, key: str) -> bool:
        try:
            safe_key = _sanitize_key(key)
        except ValueError:
            return False
        try:
            self._client.head_object(Bucket=self.bucket, Key=safe_key)
            return True
        except Exception:
            return False


def get_artifact_store() -> ArtifactStore:
    """Return configured ArtifactStore (local filesystem or S3-compatible)."""
    settings = get_settings()
    if settings.storage_backend == "s3":
        access_key = resolve_secret(settings.s3_access_key_ref) if settings.s3_access_key_ref else None
        secret_key = resolve_secret(settings.s3_secret_key_ref) if settings.s3_secret_key_ref else None
        return S3ArtifactStore(
            bucket=settings.s3_bucket,
            endpoint_url=settings.s3_endpoint_url or None,
            region=settings.s3_region,
            access_key=access_key,
            secret_key=secret_key,
        )
    return LocalArtifactStore(settings.storage_local_dir)
