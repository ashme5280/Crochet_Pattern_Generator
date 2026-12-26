import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from database import get_db
from models.customer import (
    ModerationStatus,
    PhotoKind,
    PhotoVisibility,
    ProgressPhoto,
    ShopifyCustomer,
)
from models.pattern import Pattern
from routers.proxy_guards import require_direct_admin
from routers.shopify_auth import (
    can_access_pattern,
    get_current_customer,
    get_view_context,
    is_admin_customer,
)
from services.progress_photo_storage import (
    LocalDevPhotoStorage,
    PhotoStorageBackend,
    PRESIGNED_URL_TTL_SECONDS,
    build_photo_storage_key,
    get_photo_storage,
    sanitize_and_encode_webp,
)

templates = Jinja2Templates(directory="templates")
router = APIRouter(tags=["progress-photos"])
audit_logger = logging.getLogger("ashme5280.admin_audit")

SHARE_BASE_URL = "https://patterns.ashme5280.com"


class ProgressPhotoOut(BaseModel):
    id: uuid.UUID
    pattern_id: uuid.UUID
    customer_id: int
    author_name: str | None = None
    uploader_email: str | None = None
    caption: str | None = None
    photo_kind: PhotoKind = PhotoKind.PROGRESS
    row_number: int | None = None
    visibility: PhotoVisibility
    moderation_status: ModerationStatus
    rejection_reason: str | None = None
    image_url: str
    share_url: str | None = None
    created_at: datetime


class VisibilityUpdateRequest(BaseModel):
    visibility: PhotoVisibility


class PhotoKindUpdateRequest(BaseModel):
    photo_kind: PhotoKind


class GalleryNicknameRequest(BaseModel):
    community_nickname: str | None = Field(default=None, max_length=80)
    show_nickname_in_gallery: bool = False


class ModeratePhotoRequest(BaseModel):
    action: Literal["approve", "reject"]
    rejection_reason: str | None = None


def _member_byline(customer: ShopifyCustomer | None) -> str:
    """Public/member-safe attribution: 'By Admin', 'By <nickname>', or 'By member'."""
    if customer is None:
        return "By member"
    return customer.gallery_byline(is_uploader_admin=is_admin_customer(customer))


def _build_share_url(photo: ProgressPhoto) -> str | None:
    if (
        photo.visibility == PhotoVisibility.PUBLIC
        and photo.moderation_status == ModerationStatus.APPROVED
    ):
        return f"{SHARE_BASE_URL}/community/photos?pattern_id={photo.pattern_id}#photo-{photo.id}"
    return None


def _to_photo_out(
    photo: ProgressPhoto,
    storage: PhotoStorageBackend,
    author_name: str | None = None,
    uploader_email: str | None = None,
) -> ProgressPhotoOut:
    return ProgressPhotoOut(
        id=photo.id,
        pattern_id=photo.pattern_id,
        customer_id=photo.customer_id,
        author_name=author_name,
        uploader_email=uploader_email,
        caption=photo.caption,
        photo_kind=photo.photo_kind,
        row_number=photo.row_number,
        visibility=photo.visibility,
        moderation_status=photo.moderation_status,
        rejection_reason=photo.rejection_reason,
        image_url=storage.generate_read_url(photo.storage_key),
        share_url=_build_share_url(photo),
        created_at=photo.created_at,
    )


async def _get_pattern_or_404(
    pattern_id: uuid.UUID,
    customer: ShopifyCustomer,
    db: AsyncSession,
) -> Pattern:
    res = await db.execute(select(Pattern).where(Pattern.id == pattern_id))
    pattern = res.scalar_one_or_none()
    if not pattern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pattern not found")
    if not can_access_pattern(customer, pattern):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return pattern


@router.post(
    "/api/patterns/{pattern_id}/photos",
    response_model=ProgressPhotoOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_progress_photo(
    pattern_id: uuid.UUID,
    file: UploadFile = File(...),
    visibility: PhotoVisibility = Form(PhotoVisibility.PRIVATE),
    photo_kind: PhotoKind = Form(PhotoKind.PROGRESS),
    caption: str | None = Form(default=None),
    row_number: int | None = Form(default=None),
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    await _get_pattern_or_404(pattern_id, customer, db)

    raw_bytes = await file.read()
    webp_bytes, mime_type = sanitize_and_encode_webp(raw_bytes, file.content_type)

    storage_key = build_photo_storage_key(pattern_id, customer.id)
    storage.put_private_object(storage_key, webp_bytes, mime_type)

    initial_moderation = (
        ModerationStatus.PENDING
        if visibility == PhotoVisibility.PUBLIC
        else ModerationStatus.NOT_APPLICABLE
    )
    cleaned_caption = caption.strip() if caption and caption.strip() else None
    cleaned_row_number = row_number if photo_kind == PhotoKind.PROGRESS else None

    photo = ProgressPhoto(
        pattern_id=pattern_id,
        customer_id=customer.id,
        storage_key=storage_key,
        caption=cleaned_caption,
        photo_kind=photo_kind,
        row_number=cleaned_row_number,
        visibility=visibility,
        moderation_status=initial_moderation,
    )
    db.add(photo)
    await db.commit()
    await db.refresh(photo)

    return _to_photo_out(
        photo,
        storage,
        author_name=_member_byline(customer),
        uploader_email=customer.email,
    )


@router.get("/api/patterns/{pattern_id}/photos/mine", response_model=list[ProgressPhotoOut])
async def list_my_pattern_photos(
    pattern_id: uuid.UUID,
    photo_kind: PhotoKind | None = None,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    await _get_pattern_or_404(pattern_id, customer, db)

    stmt = select(ProgressPhoto).where(
        ProgressPhoto.pattern_id == pattern_id,
        ProgressPhoto.customer_id == customer.id,
    )
    if photo_kind is not None:
        stmt = stmt.where(ProgressPhoto.photo_kind == photo_kind)

    stmt = stmt.order_by(desc(ProgressPhoto.created_at))
    res = await db.execute(stmt)
    photos = res.scalars().all()
    byline = _member_byline(customer)
    return [_to_photo_out(p, storage, author_name=byline) for p in photos]


@router.get("/api/patterns/{pattern_id}/community-photos", response_model=list[ProgressPhotoOut])
async def list_pattern_community_photos(
    pattern_id: uuid.UUID,
    photo_kind: PhotoKind | None = None,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    await _get_pattern_or_404(pattern_id, customer, db)

    stmt = (
        select(ProgressPhoto)
        .options(joinedload(ProgressPhoto.customer))
        .where(
            ProgressPhoto.pattern_id == pattern_id,
            ProgressPhoto.visibility == PhotoVisibility.PUBLIC,
            ProgressPhoto.moderation_status == ModerationStatus.APPROVED,
        )
    )
    if photo_kind is not None:
        stmt = stmt.where(ProgressPhoto.photo_kind == photo_kind)

    stmt = stmt.order_by(desc(ProgressPhoto.created_at))
    res = await db.execute(stmt)
    photos = res.scalars().all()
    return [
        _to_photo_out(p, storage, author_name=_member_byline(p.customer))
        for p in photos
    ]


@router.get("/api/community/photos", response_model=list[ProgressPhotoOut])
async def list_all_community_photos(
    pattern_id: uuid.UUID | None = None,
    photo_kind: PhotoKind | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    """Return approved community progress/finished photos across patterns."""
    stmt = (
        select(ProgressPhoto)
        .options(joinedload(ProgressPhoto.customer))
        .where(
            ProgressPhoto.visibility == PhotoVisibility.PUBLIC,
            ProgressPhoto.moderation_status == ModerationStatus.APPROVED,
        )
    )
    if pattern_id is not None:
        stmt = stmt.where(ProgressPhoto.pattern_id == pattern_id)
    if photo_kind is not None:
        stmt = stmt.where(ProgressPhoto.photo_kind == photo_kind)

    stmt = stmt.order_by(desc(ProgressPhoto.created_at)).limit(limit)
    res = await db.execute(stmt)
    photos = res.scalars().all()

    return [
        _to_photo_out(p, storage, author_name=_member_byline(p.customer))
        for p in photos
    ]


@router.get("/community/photos", response_class=HTMLResponse)
async def community_photos_page(
    request: Request,
    pattern_id: uuid.UUID | None = None,
    photo_kind: PhotoKind | None = None,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    """Member community gallery displaying only PUBLIC + APPROVED photos."""
    admin = is_admin_customer(customer)

    patterns_stmt = select(Pattern).order_by(Pattern.title)
    if not admin:
        patterns_stmt = patterns_stmt.where(Pattern.is_published.is_(True))
    patterns_res = await db.execute(patterns_stmt)
    patterns = patterns_res.scalars().all()

    stmt = (
        select(ProgressPhoto)
        .options(
            joinedload(ProgressPhoto.customer),
            joinedload(ProgressPhoto.pattern),
        )
        .where(
            ProgressPhoto.visibility == PhotoVisibility.PUBLIC,
            ProgressPhoto.moderation_status == ModerationStatus.APPROVED,
        )
    )
    if pattern_id is not None:
        stmt = stmt.where(ProgressPhoto.pattern_id == pattern_id)
    if photo_kind is not None:
        stmt = stmt.where(ProgressPhoto.photo_kind == photo_kind)

    stmt = stmt.order_by(desc(ProgressPhoto.created_at)).limit(120)
    res = await db.execute(stmt)
    rows = res.scalars().all()

    photos = [
        {
            "id": str(p.id),
            "pattern_id": str(p.pattern_id),
            "pattern_title": p.pattern.effective_title if p.pattern else "Pattern",
            "author_name": _member_byline(p.customer),
            "caption": p.caption,
            "photo_kind": p.photo_kind.value,
            "row_number": p.row_number,
            "image_url": storage.generate_read_url(p.storage_key),
            "share_url": _build_share_url(p),
            "created_at": p.created_at,
        }
        for p in rows
    ]

    view_ctx = await get_view_context(request, customer)

    return templates.TemplateResponse(
        request=request,
        name="community_photos.html",
        context={
            "customer": customer,
            "actual_is_admin": view_ctx["actual_is_admin"],
            "view_as": view_ctx["view_as"],
            "effective_is_member": view_ctx["effective_is_member"],
            "is_admin": view_ctx["effective_is_admin"],
            "patterns": patterns,
            "selected_pattern_id": str(pattern_id) if pattern_id else "",
            "selected_photo_kind": photo_kind.value if photo_kind else "",
            "photos": photos,
        },
    )


@router.get("/admin/moderation/photos", response_class=HTMLResponse)
async def admin_photo_moderation_page(
    request: Request,
    tab: Literal["queue", "audit"] = "queue",
    customer_id: int | None = None,
    pattern_id: uuid.UUID | None = None,
    visibility: PhotoVisibility | None = None,
    photo_kind: PhotoKind | None = None,
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    """Admin-only page for approving pending public photos and auditing all uploads for abuse."""
    view_ctx = await get_view_context(request, admin_customer)

    patterns_res = await db.execute(select(Pattern).order_by(Pattern.title))
    patterns = patterns_res.scalars().all()

    pending_stmt = (
        select(ProgressPhoto)
        .options(
            joinedload(ProgressPhoto.customer),
            joinedload(ProgressPhoto.pattern),
        )
        .where(
            ProgressPhoto.visibility == PhotoVisibility.PUBLIC,
            ProgressPhoto.moderation_status == ModerationStatus.PENDING,
        )
        .order_by(desc(ProgressPhoto.created_at))
    )
    pending_rows = (await db.execute(pending_stmt)).scalars().all()
    pending_photos = [
        {
            "id": str(p.id),
            "pattern_id": str(p.pattern_id),
            "pattern_title": p.pattern.effective_title if p.pattern else "Pattern",
            "customer_id": p.customer_id,
            "author_name": _member_byline(p.customer),
            "author_email": p.customer.email if p.customer else None,
            "caption": p.caption,
            "photo_kind": p.photo_kind.value,
            "row_number": p.row_number,
            "visibility": p.visibility.value,
            "moderation_status": p.moderation_status.value,
            "image_url": storage.generate_read_url(p.storage_key),
            "created_at": p.created_at,
        }
        for p in pending_rows
    ]

    audit_stmt = (
        select(ProgressPhoto)
        .options(
            joinedload(ProgressPhoto.customer),
            joinedload(ProgressPhoto.pattern),
        )
    )
    if customer_id is not None:
        audit_stmt = audit_stmt.where(ProgressPhoto.customer_id == customer_id)
    if pattern_id is not None:
        audit_stmt = audit_stmt.where(ProgressPhoto.pattern_id == pattern_id)
    if visibility is not None:
        audit_stmt = audit_stmt.where(ProgressPhoto.visibility == visibility)
    if photo_kind is not None:
        audit_stmt = audit_stmt.where(ProgressPhoto.photo_kind == photo_kind)

    audit_rows = (
        await db.execute(audit_stmt.order_by(desc(ProgressPhoto.created_at)).limit(200))
    ).scalars().all()
    audit_photos = [
        {
            "id": str(p.id),
            "pattern_id": str(p.pattern_id),
            "pattern_title": p.pattern.effective_title if p.pattern else "Pattern",
            "customer_id": p.customer_id,
            "author_name": _member_byline(p.customer),
            "author_email": p.customer.email if p.customer else None,
            "caption": p.caption,
            "visibility": p.visibility.value,
            "moderation_status": p.moderation_status.value,
            "rejection_reason": p.rejection_reason,
            "photo_kind": p.photo_kind.value,
            "row_number": p.row_number,
            "image_url": storage.generate_read_url(p.storage_key),
            "share_url": _build_share_url(p),
            "created_at": p.created_at,
        }
        for p in audit_rows
    ]

    return templates.TemplateResponse(
        request=request,
        name="admin_photo_moderation.html",
        context={
            "customer": admin_customer,
            "actual_is_admin": view_ctx["actual_is_admin"],
            "view_as": view_ctx["view_as"],
            "effective_is_member": view_ctx["effective_is_member"],
            "is_admin": view_ctx["effective_is_admin"],
            "tab": tab,
            "pending_photos": pending_photos,
            "audit_photos": audit_photos,
            "patterns": patterns,
            "filter_customer_id": customer_id if customer_id is not None else "",
            "filter_pattern_id": str(pattern_id) if pattern_id else "",
            "filter_visibility": visibility.value if visibility else "",
            "filter_photo_kind": photo_kind.value if photo_kind else "",
        },
    )


@router.post("/api/admin/progress-photos/{photo_id}/moderate", response_model=ProgressPhotoOut)
async def moderate_photo(
    photo_id: uuid.UUID,
    payload: ModeratePhotoRequest,
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    res = await db.execute(
        select(ProgressPhoto)
        .options(joinedload(ProgressPhoto.customer))
        .where(ProgressPhoto.id == photo_id)
    )
    photo = res.scalar_one_or_none()
    if not photo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    if payload.action == "approve":
        photo.moderation_status = ModerationStatus.APPROVED
        photo.rejection_reason = None
    elif payload.action == "reject":
        reason = (payload.rejection_reason or "").strip() or None
        photo.moderation_status = ModerationStatus.REJECTED
        photo.rejection_reason = reason

    await db.commit()
    await db.refresh(photo)

    audit_logger.info(
        "photo_moderated admin_id=%s photo_id=%s action=%s status=%s",
        admin_customer.id,
        photo.id,
        payload.action,
        photo.moderation_status.value,
    )

    return _to_photo_out(
        photo,
        storage,
        author_name=_member_byline(photo.customer),
        uploader_email=photo.customer.email if photo.customer else None,
    )


@router.delete("/api/progress-photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_progress_photo(
    photo_id: uuid.UUID,
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    res = await db.execute(select(ProgressPhoto).where(ProgressPhoto.id == photo_id))
    photo = res.scalar_one_or_none()
    if not photo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    storage_key = photo.storage_key
    await db.delete(photo)
    await db.commit()

    await asyncio.to_thread(storage.delete_object, storage_key)

    audit_logger.info(
        "photo_deleted admin_id=%s photo_id=%s storage_key=%s",
        admin_customer.id,
        photo_id,
        storage_key,
    )
