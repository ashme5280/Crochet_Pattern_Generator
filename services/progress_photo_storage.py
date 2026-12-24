import asyncio
import io
import logging
import os
import re
import uuid
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import HTTPException, status
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

# Guard against decompression bombs consistently across environments
Image.MAX_IMAGE_PIXELS = int(os.environ.get("PROGRESS_PHOTO_MAX_PIXELS", str(40_000_000)))

ALLOWED_MIME_TYPES = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}
MAX_UPLOAD_BYTES = int(os.environ.get("PROGRESS_PHOTO_MAX_BYTES", str(8 * 1024 * 1024)))  # 8 MB
MAX_IMAGE_DIMENSION = int(os.environ.get("PROGRESS_PHOTO_MAX_DIM", "2048"))
PRESIGNED_URL_TTL_SECONDS = int(os.environ.get("PROGRESS_PHOTO_URL_TTL", "900"))  # 15 min


def _sanitize_download_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "download.bin").strip("._")
    return cleaned or "download.bin"


def sanitize_and_encode_webp(raw_bytes: bytes, content_type: str | None) -> tuple[bytes, str]:
    """
    Validates image bytes, applies EXIF orientation, strips all EXIF/metadata
    (such as GPS coordinates), downscales oversized images, and returns WebP bytes.
    """
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty photo file")

    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Photo exceeds maximum size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB",
        )

    normalized_mime = (content_type or "").lower().split(";")[0].strip()
    if normalized_mime and normalized_mime not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported image format. Allowed: JPEG, PNG, WebP.",
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.format not in {"JPEG", "PNG", "WEBP", "MPO"}:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail=f"Unsupported image container: {img.format}",
                )

            oriented = ImageOps.exif_transpose(img)

            if oriented.width > MAX_IMAGE_DIMENSION or oriented.height > MAX_IMAGE_DIMENSION:
                oriented.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

            if oriented.mode in ("RGBA", "LA"):
                background = Image.new("RGB", oriented.size, (255, 255, 255))
                alpha = oriented.getchannel("A")
                background.paste(oriented.convert("RGB"), mask=alpha)
                rgb_img = background
            else:
                rgb_img = oriented.convert("RGB")

            out_buf = io.BytesIO()
            rgb_img.save(out_buf, format="WEBP", quality=85, method=4)
            return out_buf.getvalue(), "image/webp"

    except Image.DecompressionBombError:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Image dimensions are too large to process safely",
        )
    except UnidentifiedImageError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File is not a valid image",
        )


def _normalize_r2_endpoint(account_or_endpoint: str) -> str:
    """Normalize an R2 account ID or endpoint URL into https://<account_id>.r2.cloudflarestorage.com."""
    raw = account_or_endpoint.strip()
    if not raw:
        raise ValueError("R2_ACCOUNT_ID is empty")

    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.netloc or parsed.path).split("/", 1)[0].strip().lower()
    suffix = ".r2.cloudflarestorage.com"
    if host.endswith(suffix):
        host = host[: -len(suffix)]
    if not host:
        raise ValueError(f"Invalid R2 endpoint/account value: {account_or_endpoint!r}")

    return f"https://{host}{suffix}"


class PhotoStorageBackend(Protocol):
    def put_private_object(self, storage_key: str, data: bytes, content_type: str) -> None: ...
    def generate_read_url(self, storage_key: str, expires_in: int = PRESIGNED_URL_TTL_SECONDS) -> str: ...
    def delete_object(self, storage_key: str) -> None: ...
    async def object_exists(self, key: str) -> bool: ...
    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> str: ...
    async def download_bytes(self, key: str) -> bytes: ...


class S3PrivatePhotoStorage:
    """Stores photos and private files in a Cloudflare R2 / S3 bucket and mints presigned URLs."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None,
        access_key: str | None,
        secret_key: str | None,
        region: str = "auto",
    ) -> None:
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
            ),
        )

    def put_private_object(self, storage_key: str, data: bytes, content_type: str) -> None:
        object_key = storage_key.lstrip("/")
        self.client.put_object(
            Bucket=self.bucket,
            Key=object_key,
            Body=data,
            ContentType=content_type,
            CacheControl="private, max-age=300",
        )

    def generate_read_url(self, storage_key: str, expires_in: int = PRESIGNED_URL_TTL_SECONDS) -> str:
        object_key = storage_key.lstrip("/")
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": object_key},
            ExpiresIn=expires_in,
        )

    def delete_object(self, storage_key: str) -> None:
        object_key = storage_key.lstrip("/")
        try:
            self.client.delete_object(Bucket=self.bucket, Key=object_key)
        except ClientError as exc:
            code = (exc.response.get("Error") or {}).get("Code", "")
            if code not in {"NoSuchKey", "404"}:
                logger.warning("Failed to delete R2 object %s: %s", object_key, exc)

    async def object_exists(self, key: str) -> bool:
        object_key = key.lstrip("/")

        def _head() -> bool:
            try:
                self.client.head_object(Bucket=self.bucket, Key=object_key)
                return True
            except ClientError as exc:
                err = exc.response.get("Error") or {}
                code = str(err.get("Code", ""))
                status_code = int((exc.response.get("ResponseMetadata") or {}).get("HTTPStatusCode") or 0)
                if code in {"NoSuchKey", "404", "NotFound"} or status_code == 404:
                    return False
                raise

        return await asyncio.to_thread(_head)

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> str:
        object_key = key.lstrip("/")

        def _put() -> None:
            extra_args: dict[str, str] = {
                "Bucket": self.bucket,
                "Key": object_key,
                "Body": data,
                "ContentType": content_type,
                "CacheControl": "private, max-age=300",
            }
            if content_type == "application/pdf":
                safe_filename = _sanitize_download_filename(object_key.rsplit("/", 1)[-1])
                extra_args["ContentDisposition"] = f'attachment; filename="{safe_filename}"'
            self.client.put_object(**extra_args)

        await asyncio.to_thread(_put)
        return object_key

    async def download_bytes(self, key: str) -> bytes:
        object_key = key.lstrip("/")

        def _get() -> bytes:
            resp = self.client.get_object(Bucket=self.bucket, Key=object_key)
            body = resp["Body"]
            try:
                return body.read()
            finally:
                body.close()

        try:
            return await asyncio.to_thread(_get)
        except ClientError as exc:
            code = (exc.response.get("Error") or {}).get("Code", "")
            if code in {"NoSuchKey", "404"}:
                raise FileNotFoundError(f"Object not found in R2: {object_key}") from exc
            raise


class LocalDevPhotoStorage:
    """Local fallback when R2/S3 bucket env vars are not configured."""

    def __init__(self, base_dir: str = "/tmp/ashme5280_progress_photos") -> None:
        self.base_path = Path(base_dir)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _resolve_safe(self, storage_key: str) -> Path:
        candidate = (self.base_path / storage_key.lstrip("/")).resolve()
        if not candidate.is_relative_to(self.base_path.resolve()):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage key")
        return candidate

    def put_private_object(self, storage_key: str, data: bytes, content_type: str) -> None:
        dest = self._resolve_safe(storage_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    def generate_read_url(self, storage_key: str, expires_in: int = PRESIGNED_URL_TTL_SECONDS) -> str:
        rel_key = storage_key.lstrip("/")
        return f"/api/progress-photos/media/{rel_key}"

    def delete_object(self, storage_key: str) -> None:
        dest = self._resolve_safe(storage_key)
        if dest.exists():
            dest.unlink()

    async def object_exists(self, key: str) -> bool:
        dest = self._resolve_safe(key)
        return await asyncio.to_thread(dest.exists)

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> str:
        rel_key = key.lstrip("/")
        dest = self._resolve_safe(rel_key)
        await asyncio.to_thread(dest.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(dest.write_bytes, data)
        return rel_key

    async def download_bytes(self, key: str) -> bytes:
        rel_key = key.lstrip("/")
        dest = self._resolve_safe(rel_key)
        if not dest.exists():
            raise FileNotFoundError(f"File not found: {rel_key}")
        return await asyncio.to_thread(dest.read_bytes)


def build_photo_storage_key(pattern_id: uuid.UUID, customer_id: int) -> str:
    return f"progress/{pattern_id}/{customer_id}/{uuid.uuid4()}.webp"


def build_pattern_pdf_storage_key(pattern_id: uuid.UUID, filename: str) -> str:
    safe_name = _sanitize_download_filename(filename)
    if not safe_name.lower().endswith(".pdf"):
        safe_name = f"{safe_name}.pdf"
    return f"patterns/{pattern_id}/original/{safe_name}"


def get_photo_storage() -> PhotoStorageBackend:
    r2_bucket = (os.environ.get("R2_BUCKET_NAME") or "").strip()
    r2_account_id = (os.environ.get("R2_ACCOUNT_ID") or "").strip()
    r2_access_key = (os.environ.get("R2_ACCESS_KEY_ID") or "").strip()
    r2_secret_key = (os.environ.get("R2_SECRET_ACCESS_KEY") or "").strip()

    if r2_bucket and r2_account_id and r2_access_key and r2_secret_key:
        endpoint_url = _normalize_r2_endpoint(r2_account_id)
        logger.debug("Using R2 storage bucket=%s endpoint=%s", r2_bucket, endpoint_url)
        return S3PrivatePhotoStorage(
            bucket=r2_bucket,
            endpoint_url=endpoint_url,
            access_key=r2_access_key,
            secret_key=r2_secret_key,
            region="auto",
        )

    s3_bucket = (os.environ.get("PROGRESS_PHOTO_S3_BUCKET") or "").strip()
    if s3_bucket:
        raw_endpoint = (os.environ.get("PROGRESS_PHOTO_S3_ENDPOINT_URL") or "").strip()
        endpoint_url = (
            _normalize_r2_endpoint(raw_endpoint)
            if "r2.cloudflarestorage.com" in raw_endpoint
            else (raw_endpoint or None)
        )
        return S3PrivatePhotoStorage(
            bucket=s3_bucket,
            endpoint_url=endpoint_url,
            access_key=(os.environ.get("PROGRESS_PHOTO_S3_ACCESS_KEY_ID") or "").strip() or None,
            secret_key=(os.environ.get("PROGRESS_PHOTO_S3_SECRET_ACCESS_KEY") or "").strip() or None,
            region=(os.environ.get("PROGRESS_PHOTO_S3_REGION") or "auto").strip(),
        )

    env_name = (os.environ.get("ENV") or os.environ.get("RENDER") or "").strip().lower()
    if env_name in {"production", "prod", "true"}:
        logger.warning(
            "R2/S3 storage env vars missing in production; falling back to ephemeral local storage at /tmp/ashme5280_progress_photos"
        )

    return LocalDevPhotoStorage()
