import hashlib
import io
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.orm.attributes import flag_modified

from database import get_db
from models.customer import ModerationStatus, PhotoVisibility, ProgressPhoto, ShopifyCustomer
from models.pattern import Pattern
from routers.proxy_guards import require_direct_admin
from routers.shopify_auth import is_admin_customer, redis
from services.progress_photo_storage import (
    PhotoStorageBackend,
    build_pattern_pdf_storage_key,
    build_photo_storage_key,
    get_photo_storage,
    sanitize_and_encode_webp,
)

router = APIRouter(
    prefix="/api/admin/patterns",
    tags=["admin-patterns"],
    dependencies=[Depends(require_direct_admin)],
)
media_router = APIRouter(
    tags=["pattern-media"],
    dependencies=[Depends(require_direct_admin)],
)
audit_logger = logging.getLogger("ashme5280.admin_audit")

LIBRARY_TUTORIAL_REDIS_KEY = "site:library_tutorial"
MAX_ORIGINAL_PDF_BYTES = 50 * 1024 * 1024

ALLOWED_QA_KEYS = frozenset({
    "pattern_parsed",
    "updated_title",
    "sku_shopify",
    "creator_label",
    "profile_photo",
    "original_pdf",
    "additional_photos",
    "supplies_colors_labels",
    "videos_uploaded",
    "progress_photos",
})


def _safe_pdf_filename(name: str | None) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "pattern.pdf").strip("._")
    if not cleaned:
        return "pattern.pdf"
    return cleaned if cleaned.lower().endswith(".pdf") else f"{cleaned}.pdf"


def _normalize_hex(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lower()
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"
    return cleaned if re.fullmatch(r"#[0-9a-f]{6}", cleaned) else None


def _normalize_color_key(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", raw.strip().lower())


class SupplyOverrideItem(BaseModel):
    id: str | None = None
    item_type: Literal["yarn", "hook", "notion"] = "yarn"
    name: str = Field(..., min_length=1, max_length=255)
    color_code: str | None = Field(default=None, max_length=64)
    pill_color: str | None = Field(default=None, max_length=64)
    yarn_weight: str | None = Field(default=None, max_length=64)
    quantity: float | None = None
    unit: str | None = Field(default=None, max_length=32)


class TutorialOverrideItem(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    url: str = Field(..., min_length=1, max_length=2048)
    start_sec: int | None = Field(default=None, ge=0, le=86400)
    hidden: bool = False


class AdminQaChecklistPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hidden: bool | None = None
    items: dict[str, bool] = Field(default_factory=dict)


class ColorOverrideItem(BaseModel):
    label: str | None = Field(default=None, max_length=32)
    bg_hex: str | None = Field(default=None, pattern=r"^#?[0-9a-fA-F]{6}$")
    text_hex: str | None = Field(default=None, pattern=r"^#?[0-9a-fA-F]{6}$")


class PatternAdminOverrideRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    designer: str | None = Field(default=None, max_length=255)
    pattern_note: str | None = None
    color_labels: dict[str, str | dict[str, Any]] | None = None
    color_overrides: dict[str, ColorOverrideItem] | None = None
    supplies: list[SupplyOverrideItem] | None = None
    tutorials: list[TutorialOverrideItem] | None = None
    qa_checklist: AdminQaChecklistPatch | None = None
    clear_keys: list[
        Literal[
            "title",
            "designer",
            "pattern_note",
            "color_labels",
            "color_overrides",
            "supplies",
            "tutorials",
            "qa_checklist",
        ]
    ] = Field(default_factory=list)


class PatternAdminOverrideResponse(BaseModel):
    pattern_id: uuid.UUID
    title: str
    designer: str | None
    pattern_note: str | None
    colors: list[dict[str, Any]]
    supplies: list[dict[str, Any]]
    tutorials: list[dict[str, Any]]
    qa_checklist: dict[str, Any] = Field(default_factory=lambda: {"hidden": False, "items": {}})
    admin_overrides: dict[str, Any]
    updated_by_admin_id: int | None
    updated_at: datetime


class RemoveGalleryPhotoRequest(BaseModel):
    storage_key: str


class LibraryTutorialRequest(BaseModel):
    title: str = Field(default="How to Use the Pattern Customizer", max_length=255)
    url: str = Field(default="", max_length=2048)
    hidden: bool = False


@router.put("/site/library-tutorial")
async def update_library_tutorial(payload: LibraryTutorialRequest):
    data = {
        "title": (payload.title or "How to Use the Pattern Customizer").strip(),
        "url": (payload.url or "").strip(),
        "hidden": bool(payload.hidden),
    }
    await redis.set(LIBRARY_TUTORIAL_REDIS_KEY, json.dumps(data))
    return data


async def _get_pattern_or_404(
    pattern_id: uuid.UUID,
    db: AsyncSession,
    *,
    load_supplies: bool = False,
) -> Pattern:
    stmt = select(Pattern).where(Pattern.id == pattern_id)
    if load_supplies:
        stmt = stmt.options(selectinload(Pattern.supplies))
    res = await db.execute(stmt)
    pattern = res.scalar_one_or_none()
    if not pattern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pattern not found.")
    return pattern


async def _resolve_storage_key(
    *,
    pattern_id: uuid.UUID,
    admin_customer: ShopifyCustomer,
    db: AsyncSession,
    storage: PhotoStorageBackend,
    file: UploadFile | None,
    storage_key: str | None,
) -> str:
    if file is not None and file.filename:
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")
        webp_bytes, mime_type = sanitize_and_encode_webp(raw_bytes, file.content_type)
        key = build_photo_storage_key(pattern_id, admin_customer.id)
        storage.put_private_object(key, webp_bytes, mime_type)
        return key

    cleaned_key = (storage_key or "").strip()
    if not cleaned_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either an image file upload or a customer gallery photo storage_key.",
        )

    res = await db.execute(
        select(ProgressPhoto).where(
            ProgressPhoto.pattern_id == pattern_id,
            ProgressPhoto.storage_key == cleaned_key,
        )
    )
    photo = res.scalar_one_or_none()
    if not photo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected customer gallery photo was not found for this pattern.",
        )
    return photo.storage_key


def _touch_pattern_admin_metadata(pattern: Pattern, admin_id: int, now_utc: datetime) -> None:
    pattern.updated_by_admin_id = admin_id
    if hasattr(pattern, "updated_at"):
        pattern.updated_at = now_utc
    flag_modified(pattern, "admin_overrides")


def _normalize_qa_checklist(raw_qa: Any) -> dict[str, Any]:
    if not isinstance(raw_qa, dict):
        return {"hidden": False, "items": {}}
    raw_items = raw_qa.get("items")
    items = (
        {
            str(k): bool(v)
            for k, v in raw_items.items()
            if str(k) in ALLOWED_QA_KEYS
        }
        if isinstance(raw_items, dict)
        else {}
    )
    return {
        "hidden": bool(raw_qa.get("hidden", False)),
        "items": items,
    }


@media_router.post("/api/admin/patterns/{pattern_id}/original-pdf")
async def upload_pattern_original_pdf(
    pattern_id: uuid.UUID,
    file: UploadFile = File(...),
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    pattern = await _get_pattern_or_404(pattern_id, db)

    is_pdf = (
        (file.content_type or "").lower() == "application/pdf"
        or (file.filename or "").lower().endswith(".pdf")
    )
    if not is_pdf:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only PDF files are allowed.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded PDF is empty.")
    if len(pdf_bytes) > MAX_ORIGINAL_PDF_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="PDF exceeds maximum size.")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid PDF header.")

    safe_filename = _safe_pdf_filename(file.filename)
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    storage_key = build_pattern_pdf_storage_key(pattern_id, safe_filename)

    # Store original PDF directly in R2 without invoking the AST parser
    await storage.upload_bytes(storage_key, pdf_bytes, content_type="application/pdf")

    overrides = dict(pattern.admin_overrides or {})
    previous_key = overrides.get("original_pdf_key")
    overrides["original_pdf_key"] = storage_key
    overrides["original_pdf_filename"] = safe_filename
    overrides["original_pdf_sha256"] = sha256
    overrides["original_pdf_size"] = len(pdf_bytes)
    pattern.admin_overrides = overrides

    if hasattr(pattern, "original_pdf_key"):
        pattern.original_pdf_key = storage_key
    if hasattr(pattern, "parse_status") and not getattr(pattern, "ast_json", None):
        pattern.parse_status = "skipped"

    _touch_pattern_admin_metadata(pattern, admin_customer.id, datetime.now(timezone.utc))

    audit_logger.info(
        "ADMIN_UPLOAD_ORIGINAL_PDF admin_id=%s pattern_id=%s key=%s sha256=%s",
        admin_customer.id,
        pattern.id,
        storage_key,
        sha256,
    )

    await db.commit()
    await db.refresh(pattern)

    if isinstance(previous_key, str) and previous_key and previous_key != storage_key:
        storage.delete_object(previous_key)

    return {
        "pattern_id": str(pattern.id),
        "original_pdf_key": storage_key,
        "original_pdf_filename": safe_filename,
        "original_pdf_size": len(pdf_bytes),
        "download_url": f"/api/admin/patterns/{pattern.id}/original-pdf",
    }


@media_router.get("/api/admin/patterns/{pattern_id}/original-pdf")
async def download_pattern_original_pdf(
    pattern_id: uuid.UUID,
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    pattern = await _get_pattern_or_404(pattern_id, db)
    overrides = pattern.admin_overrides or {}

    storage_key = getattr(pattern, "original_pdf_key", None) or overrides.get("original_pdf_key")
    if not storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Original PDF not found.")

    filename = _safe_pdf_filename(overrides.get("original_pdf_filename") or f"{pattern_id}.pdf")

    try:
        pdf_bytes = await storage.download_bytes(storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Original PDF missing in storage.")

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Length": str(len(pdf_bytes)),
        },
    )


@router.patch("/{pattern_id}/overrides", response_model=PatternAdminOverrideResponse)
async def update_pattern_admin_overrides(
    pattern_id: uuid.UUID,
    payload: PatternAdminOverrideRequest,
    db: AsyncSession = Depends(get_db),
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
) -> PatternAdminOverrideResponse:
    pattern = await _get_pattern_or_404(pattern_id, db, load_supplies=True)
    overrides: dict[str, Any] = dict(pattern.admin_overrides or {})

    for key in payload.clear_keys:
        overrides.pop(key, None)

    if payload.title is not None:
        overrides["title"] = payload.title.strip()
    if payload.designer is not None:
        cleaned_designer = payload.designer.strip()
        overrides["designer"] = cleaned_designer or None
    if payload.pattern_note is not None:
        overrides["pattern_note"] = payload.pattern_note

    if payload.color_labels is not None:
        existing_labels: dict[str, Any] = {
            _normalize_color_key(k): v
            for k, v in (overrides.get("color_labels") or {}).items()
            if _normalize_color_key(k)
        }
        for orig_color_name, new_val in payload.color_labels.items():
            key = _normalize_color_key(orig_color_name)
            if not key:
                continue
            if isinstance(new_val, str):
                trimmed = new_val.strip()
                if trimmed:
                    existing_labels[key] = trimmed
                else:
                    existing_labels.pop(key, None)
            elif isinstance(new_val, dict):
                prev_dict = (
                    existing_labels.get(key)
                    if isinstance(existing_labels.get(key), dict)
                    else {}
                )
                merged_dict = {**prev_dict, **new_val}
                if merged_dict:
                    existing_labels[key] = merged_dict
                else:
                    existing_labels.pop(key, None)
        if existing_labels:
            overrides["color_labels"] = existing_labels
        else:
            overrides.pop("color_labels", None)

    if payload.color_overrides is not None:
        existing_overrides: dict[str, Any] = {
            _normalize_color_key(k): v
            for k, v in (overrides.get("color_overrides") or {}).items()
            if _normalize_color_key(k)
        }
        existing_labels: dict[str, Any] = {
            _normalize_color_key(k): v
            for k, v in (overrides.get("color_labels") or {}).items()
            if _normalize_color_key(k)
        }
        for orig_color_name, item in payload.color_overrides.items():
            key = _normalize_color_key(orig_color_name)
            if not key:
                continue
            prev = dict(existing_overrides.get(key) or {})
            if item.label is not None:
                trimmed = item.label.strip()
                if trimmed:
                    prev["label"] = trimmed
                    existing_labels[key] = trimmed
                else:
                    prev.pop("label", None)
                    existing_labels.pop(key, None)
            bg = _normalize_hex(item.bg_hex)
            if bg:
                prev["bg_hex"] = bg
            fg = _normalize_hex(item.text_hex)
            if fg:
                prev["text_hex"] = fg
            if prev:
                existing_overrides[key] = prev
            else:
                existing_overrides.pop(key, None)
        if existing_overrides:
            overrides["color_overrides"] = existing_overrides
        else:
            overrides.pop("color_overrides", None)
        if existing_labels:
            overrides["color_labels"] = existing_labels
        else:
            overrides.pop("color_labels", None)

    if payload.supplies is not None:
        overrides["supplies"] = [item.model_dump() for item in payload.supplies]

    if payload.tutorials is not None:
        cleaned_tutorials = [
            {
                "title": item.title.strip(),
                "url": item.url.strip(),
                "hidden": bool(item.hidden),
                **({"start_sec": item.start_sec} if item.start_sec is not None else {}),
            }
            for item in payload.tutorials
            if item.url.strip()
        ]
        if cleaned_tutorials:
            overrides["tutorials"] = cleaned_tutorials
        else:
            overrides.pop("tutorials", None)

    if payload.qa_checklist is not None:
        existing_qa = _normalize_qa_checklist(overrides.get("qa_checklist"))
        merged_items = dict(existing_qa["items"])
        for raw_key, checked in payload.qa_checklist.items.items():
            key_str = str(raw_key).strip()
            if key_str in ALLOWED_QA_KEYS:
                merged_items[key_str] = bool(checked)
        hidden_val = (
            bool(payload.qa_checklist.hidden)
            if payload.qa_checklist.hidden is not None
            else existing_qa["hidden"]
        )
        overrides["qa_checklist"] = {
            "hidden": hidden_val,
            "items": merged_items,
        }

    now_utc = datetime.now(timezone.utc)
    pattern.admin_overrides = overrides
    _touch_pattern_admin_metadata(pattern, admin_customer.id, now_utc)

    db.add(pattern)
    await db.commit()
    await db.refresh(pattern)

    effective_tutorials = (
        getattr(pattern, "effective_tutorials", None)
        or (pattern.admin_overrides or {}).get("tutorials")
        or []
    )
    normalized_qa = _normalize_qa_checklist((pattern.admin_overrides or {}).get("qa_checklist"))

    return PatternAdminOverrideResponse(
        pattern_id=pattern.id,
        title=pattern.effective_title,
        designer=pattern.effective_designer,
        pattern_note=pattern.effective_pattern_note,
        colors=pattern.effective_colors,
        supplies=pattern.effective_supplies,
        tutorials=list(effective_tutorials),
        qa_checklist=normalized_qa,
        admin_overrides=pattern.admin_overrides,
        updated_by_admin_id=pattern.updated_by_admin_id,
        updated_at=getattr(pattern, "updated_at", None) or now_utc,
    )


@media_router.get("/api/admin/patterns/{pattern_id}/gallery-candidates")
async def list_pattern_gallery_candidates(
    pattern_id: uuid.UUID,
    scope: Literal["approved", "all"] = "approved",
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    await _get_pattern_or_404(pattern_id, db)

    stmt = (
        select(ProgressPhoto)
        .options(joinedload(ProgressPhoto.customer))
        .where(ProgressPhoto.pattern_id == pattern_id)
        .order_by(desc(ProgressPhoto.created_at))
        .limit(100)
    )
    if scope == "approved":
        stmt = stmt.where(
            ProgressPhoto.visibility == PhotoVisibility.PUBLIC,
            ProgressPhoto.moderation_status == ModerationStatus.APPROVED,
        )

    res = await db.execute(stmt)
    photos = res.scalars().all()

    return [
        {
            "id": str(p.id),
            "storage_key": p.storage_key,
            "image_url": storage.generate_read_url(p.storage_key),
            "caption": p.caption,
            "row_number": p.row_number,
            "visibility": p.visibility.value,
            "moderation_status": p.moderation_status.value,
            "author_label": (
                p.customer.gallery_byline(is_uploader_admin=is_admin_customer(p.customer))
                if p.customer
                else "By member"
            ),
            "uploader_email": p.customer.email if p.customer else None,
        }
        for p in photos
    ]


@media_router.post("/api/admin/patterns/{pattern_id}/profile-photo")
async def set_pattern_profile_photo(
    pattern_id: uuid.UUID,
    file: UploadFile | None = File(default=None),
    storage_key: str | None = Form(default=None),
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    pattern = await _get_pattern_or_404(pattern_id, db)
    resolved_key = await _resolve_storage_key(
        pattern_id=pattern_id,
        admin_customer=admin_customer,
        db=db,
        storage=storage,
        file=file,
        storage_key=storage_key,
    )

    overrides = dict(pattern.admin_overrides or {})
    previous_key = overrides.get("profile_photo_key")
    overrides["profile_photo_key"] = resolved_key
    pattern.admin_overrides = overrides
    _touch_pattern_admin_metadata(pattern, admin_customer.id, datetime.now(timezone.utc))

    audit_logger.info(
        "ADMIN_SET_PROFILE_PHOTO admin_id=%s pattern_id=%s storage_key=%s",
        admin_customer.id,
        pattern.id,
        resolved_key,
    )

    await db.commit()
    await db.refresh(pattern)

    if isinstance(previous_key, str) and previous_key and previous_key != resolved_key:
        gallery_keys = set(overrides.get("gallery_photo_keys") or [])
        in_progress = (
            await db.execute(
                select(ProgressPhoto.id).where(ProgressPhoto.storage_key == previous_key).limit(1)
            )
        ).scalar_one_or_none()
        if previous_key not in gallery_keys and in_progress is None:
            storage.delete_object(previous_key)

    return {
        "profile_photo_key": resolved_key,
        "profile_photo_url": storage.generate_read_url(resolved_key),
    }


@media_router.post("/api/admin/patterns/{pattern_id}/gallery-photos")
async def add_pattern_gallery_photo(
    pattern_id: uuid.UUID,
    file: UploadFile | None = File(default=None),
    storage_key: str | None = Form(default=None),
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    pattern = await _get_pattern_or_404(pattern_id, db)
    resolved_key = await _resolve_storage_key(
        pattern_id=pattern_id,
        admin_customer=admin_customer,
        db=db,
        storage=storage,
        file=file,
        storage_key=storage_key,
    )

    overrides = dict(pattern.admin_overrides or {})
    existing = [k for k in (overrides.get("gallery_photo_keys") or []) if isinstance(k, str) and k.strip()]
    if resolved_key not in existing:
        existing.append(resolved_key)
    overrides["gallery_photo_keys"] = existing
    pattern.admin_overrides = overrides
    _touch_pattern_admin_metadata(pattern, admin_customer.id, datetime.now(timezone.utc))

    audit_logger.info(
        "ADMIN_ADD_GALLERY_PHOTO admin_id=%s pattern_id=%s storage_key=%s",
        admin_customer.id,
        pattern.id,
        resolved_key,
    )

    await db.commit()
    await db.refresh(pattern)

    return {
        "gallery_photo_keys": existing,
        "gallery_photos": [
            {"storage_key": k, "image_url": storage.generate_read_url(k)}
            for k in existing
        ],
    }


@media_router.delete("/api/admin/patterns/{pattern_id}/gallery-photos")
async def remove_pattern_gallery_photo(
    pattern_id: uuid.UUID,
    payload: RemoveGalleryPhotoRequest,
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    pattern = await _get_pattern_or_404(pattern_id, db)
    target = payload.storage_key.strip()

    overrides = dict(pattern.admin_overrides or {})
    existing = [k for k in (overrides.get("gallery_photo_keys") or []) if isinstance(k, str) and k.strip()]
    updated = [k for k in existing if k != target]

    overrides["gallery_photo_keys"] = updated
    pattern.admin_overrides = overrides
    _touch_pattern_admin_metadata(pattern, admin_customer.id, datetime.now(timezone.utc))

    audit_logger.info(
        "ADMIN_REMOVE_GALLERY_PHOTO admin_id=%s pattern_id=%s storage_key=%s",
        admin_customer.id,
        pattern.id,
        target,
    )

    await db.commit()
    await db.refresh(pattern)

    return {
        "gallery_photo_keys": updated,
        "gallery_photos": [
            {"storage_key": k, "image_url": storage.generate_read_url(k)}
            for k in updated
        ],
    }
