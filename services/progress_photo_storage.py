import io
import os
import uuid
from pathlib import Path
from typing import Protocol

import boto3
from botocore.exceptions import ClientError
from fastapi import HTTPException, status
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_MIME_TYPES = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}
MAX_UPLOAD_BYTES = int(os.environ.get("PROGRESS_PHOTO_MAX_BYTES", str(8 * 1024 * 1024)))  # 8 MB
MAX_IMAGE_DIMENSION = int(os.environ.get("PROGRESS_PHOTO_MAX_DIM", "2048"))
PRESIGNED_URL_TTL_SECONDS = int(os.environ.get("PROGRESS_PHOTO_URL_TTL", "900"))  # 15 min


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

            # Honor camera rotation before stripping EXIF metadata
            oriented = ImageOps.exif_transpose(img)

            if oriented.width > MAX_IMAGE_DIMENSION or oriented.height > MAX_IMAGE_DIMENSION:
                oriented.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

            if oriented.mode in ("RGBA", "LA"):
                # Flatten alpha onto clean white background for consistent WebP rendering
                background = Image.new("RGB", oriented.size, (255, 255, 255))
                alpha = oriented.getchannel("A")
                background.paste(oriented.convert("RGB"), mask=alpha)
                rgb_img = background
            else:
                rgb_img = oriented.convert("RGB")

            out_buf = io.BytesIO()
            # Omitting `exif=` and `icc_profile=` ensures metadata is not carried over
            rgb_img.save(out_buf, format="WEBP", quality=85, method=4)
            return out_buf.getvalue(), "image/webp"

    except UnidentifiedImageError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File is not a valid image",
        )


class PhotoStorageBackend(Protocol):
    def put_private_object(self, storage_key: str, data: bytes, content_type: str) -> None: ...
    def generate_read_url(self, storage_key: str, expires_in: int = PRESIGNED_URL_TTL_SECONDS) -> str: ...
    def delete_object(self, storage_key: str) -> None: ...


class S3PrivatePhotoStorage:
    """Stores photos in a private S3 / Cloudflare R2 bucket and mints short-lived presigned URLs."""

    def __init__(self) -> None:
        self.bucket = os.environ["PROGRESS_PHOTO_S3_BUCKET"]
        region = os.environ.get("PROGRESS_PHOTO_S3_REGION", "auto")
        endpoint_url = os.environ.get("PROGRESS_PHOTO_S3_ENDPOINT_URL") or None
        access_key = os.environ.get("PROGRESS_PHOTO_S3_ACCESS_KEY_ID") or None
        secret_key = os.environ.get("PROGRESS_PHOTO_S3_SECRET_ACCESS_KEY") or None

        self.client = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
        )

    def put_private_object(self, storage_key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=storage_key,
            Body=data,
            ContentType=content_type,
            CacheControl="private, max-age=300",
        )

    def generate_read_url(self, storage_key: str, expires_in: int = PRESIGNED_URL_TTL_SECONDS) -> str:
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": storage_key},
            ExpiresIn=expires_in,
        )

    def delete_object(self, storage_key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=storage_key)
        except ClientError:
            pass


class LocalDevPhotoStorage:
    """Local fallback when S3/R2 bucket env vars are not configured."""

    def __init__(self, base_dir: str = "/tmp/ashme5280_progress_photos") -> None:
        self.base_path = Path(base_dir)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _resolve_safe(self, storage_key: str) -> Path:
        candidate = (self.base_path / storage_key).resolve()
        if not candidate.is_relative_to(self.base_path.resolve()):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage key")
        return candidate

    def put_private_object(self, storage_key: str, data: bytes, content_type: str) -> None:
        dest = self._resolve_safe(storage_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    def generate_read_url(self, storage_key: str, expires_in: int = PRESIGNED_URL_TTL_SECONDS) -> str:
        # Served through an authenticated FastAPI endpoint (never direct static exposure)
        return f"/api/progress-photos/media/{storage_key}"

    def delete_object(self, storage_key: str) -> None:
        dest = self._resolve_safe(storage_key)
        if dest.exists():
            dest.unlink()


def build_photo_storage_key(pattern_id: uuid.UUID, customer_id: int) -> str:
    return f"progress/{pattern_id}/{customer_id}/{uuid.uuid4()}.webp"


def get_photo_storage() -> PhotoStorageBackend:
    if os.environ.get("PROGRESS_PHOTO_S3_BUCKET"):
        return S3PrivatePhotoStorage()
    return LocalDevPhotoStorage()
