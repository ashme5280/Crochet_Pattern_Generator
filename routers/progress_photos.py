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
    patterns_res = await db.execute(select(Pattern).order_by(Pattern.title))
    patterns = patterns_res.scalars().all()

    queue_stmt = (
        select(ProgressPhoto)
        .options(
            joinedload(ProgressPhoto.customer),
            joinedload(ProgressPhoto.pattern),
        )
        .where(
            ProgressPhoto.visibility == PhotoVisibility.PUBLIC,
            ProgressPhoto.moderation_status == ModerationStatus.PENDING,
        )
        .order_by(ProgressPhoto.created_at)
    )
    queue_res = await db.execute(queue_stmt)
    pending_rows = queue_res.scalars().all()

    audit_rows: list[ProgressPhoto] = []
    if tab == "audit":
        audit_stmt = (
            select(ProgressPhoto)
            .options(
                joinedload(ProgressPhoto.customer),
                joinedload(ProgressPhoto.pattern),
            )
            .order_by(desc(ProgressPhoto.created_at))
            .limit(150)
        )
        if customer_id is not None:
            audit_stmt = audit_stmt.where(ProgressPhoto.customer_id == customer_id)
        if pattern_id is not None:
            audit_stmt = audit_stmt.where(ProgressPhoto.pattern_id == pattern_id)
        if visibility is not None:
            audit_stmt = audit_stmt.where(ProgressPhoto.visibility == visibility)
        if photo_kind is not None:
            audit_stmt = audit_stmt.where(ProgressPhoto.photo_kind == photo_kind)

        audit_res = await db.execute(audit_stmt)
        audit_rows = audit_res.scalars().all()

        audit_logger.warning(
            "ADMIN_MODERATION_PAGE_AUDIT admin_id=%s filter_customer_id=%s filter_pattern_id=%s filter_visibility=%s filter_photo_kind=%s count=%s",
            admin_customer.id,
            customer_id,
            pattern_id,
            visibility.value if visibility else None,
            photo_kind.value if photo_kind else None,
            len(audit_rows),
        )

    def _serialize_admin(p: ProgressPhoto) -> dict:
        return {
            "id": str(p.id),
            "pattern_id": str(p.pattern_id),
            "pattern_title": p.pattern.effective_title if p.pattern else "Pattern",
            "customer_id": p.customer_id,
            "author_label": _member_byline(p.customer),
            "author_name": (
                (p.customer.display_name or p.customer.email)
                if p.customer
                else f"Member #{p.customer_id}"
            ),
            "author_email": p.customer.email if p.customer else None,
            "caption": p.caption,
            "photo_kind": p.photo_kind.value,
            "row_number": p.row_number,
            "visibility": p.visibility.value,
            "moderation_status": p.moderation_status.value,
            "rejection_reason": p.rejection_reason,
            "image_url": storage.generate_read_url(p.storage_key),
            "created_at": p.created_at,
        }

    view_ctx = await get_view_context(request, admin_customer)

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
            "patterns": patterns,
            "pending_photos": [_serialize_admin(p) for p in pending_rows],
            "audit_photos": [_serialize_admin(p) for p in audit_rows],
            "filter_customer_id": customer_id if customer_id is not None else "",
            "filter_pattern_id": str(pattern_id) if pattern_id else "",
            "filter_visibility": visibility.value if visibility else "",
            "filter_photo_kind": photo_kind.value if photo_kind else "",
        },
    )


@router.patch("/api/progress-photos/{photo_id}/visibility", response_model=ProgressPhotoOut)
async def update_my_photo_visibility(
    photo_id: uuid.UUID,
    payload: VisibilityUpdateRequest,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    res = await db.execute(select(ProgressPhoto).where(ProgressPhoto.id == photo_id))
    photo = res.scalar_one_or_none()
    if not photo or photo.customer_id != customer.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    photo.visibility = payload.visibility
    if payload.visibility == PhotoVisibility.PUBLIC:
        photo.moderation_status = ModerationStatus.PENDING
        photo.reviewed_by_admin_id = None
        photo.reviewed_at = None
        photo.rejection_reason = None
    else:
        photo.moderation_status = ModerationStatus.NOT_APPLICABLE

    db.add(photo)
    await db.commit()
    await db.refresh(photo)
    return _to_photo_out(photo, storage, author_name=_member_byline(customer))


@router.patch("/api/progress-photos/{photo_id}/kind", response_model=ProgressPhotoOut)
async def update_my_photo_kind(
    photo_id: uuid.UUID,
    payload: PhotoKindUpdateRequest,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    res = await db.execute(select(ProgressPhoto).where(ProgressPhoto.id == photo_id))
    photo = res.scalar_one_or_none()
    if not photo or photo.customer_id != customer.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    photo.photo_kind = payload.photo_kind
    if payload.photo_kind == PhotoKind.FINISHED:
        photo.row_number = None

    db.add(photo)
    await db.commit()
    await db.refresh(photo)
    return _to_photo_out(photo, storage, author_name=_member_byline(customer))


@router.delete("/api/progress-photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_progress_photo(
    photo_id: uuid.UUID,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    res = await db.execute(select(ProgressPhoto).where(ProgressPhoto.id == photo_id))
    photo = res.scalar_one_or_none()
    if not photo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    admin = is_admin_customer(customer)
    if photo.customer_id != customer.id and not admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    if admin and photo.customer_id != customer.id:
        audit_logger.warning(
            "ADMIN_PHOTO_DELETE admin_id=%s photo_id=%s owner_id=%s visibility=%s",
            customer.id,
            photo.id,
            photo.customer_id,
            photo.visibility.value,
        )

    storage.delete_object(photo.storage_key)
    await db.delete(photo)
    await db.commit()


@router.get("/api/admin/progress-photos/queue", response_model=list[ProgressPhotoOut])
async def admin_list_pending_photos(
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    stmt = (
        select(ProgressPhoto)
        .options(joinedload(ProgressPhoto.customer))
        .where(
            ProgressPhoto.visibility == PhotoVisibility.PUBLIC,
            ProgressPhoto.moderation_status == ModerationStatus.PENDING,
        )
        .order_by(ProgressPhoto.created_at)
    )
    res = await db.execute(stmt)
    photos = res.scalars().all()
    return [
        _to_photo_out(
            p,
            storage,
            author_name=_member_byline(p.customer),
            uploader_email=p.customer.email if p.customer else None,
        )
        for p in photos
    ]


@router.post("/api/admin/progress-photos/{photo_id}/moderate", response_model=ProgressPhotoOut)
async def admin_moderate_photo(
    photo_id: uuid.UUID,
    payload: ModeratePhotoRequest,
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    stmt = (
        select(ProgressPhoto)
        .options(joinedload(ProgressPhoto.customer))
        .where(ProgressPhoto.id == photo_id)
    )
    res = await db.execute(stmt)
    photo = res.scalar_one_or_none()
    if not photo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    photo.reviewed_by_admin_id = admin_customer.id
    photo.reviewed_at = datetime.now(timezone.utc)

    if payload.action == "approve":
        photo.visibility = PhotoVisibility.PUBLIC
        photo.moderation_status = ModerationStatus.APPROVED
        photo.rejection_reason = None
    else:
        photo.moderation_status = ModerationStatus.REJECTED
        photo.rejection_reason = (payload.rejection_reason or "").strip() or None

    audit_logger.info(
        "ADMIN_PHOTO_MODERATE admin_id=%s photo_id=%s action=%s status=%s",
        admin_customer.id,
        photo.id,
        payload.action,
        photo.moderation_status.value,
    )

    db.add(photo)
    await db.commit()
    await db.refresh(photo)
    return _to_photo_out(
        photo,
        storage,
        author_name=_member_byline(photo.customer),
        uploader_email=photo.customer.email if photo.customer else None,
    )


@router.get("/api/admin/progress-photos/audit", response_model=list[ProgressPhotoOut])
async def admin_audit_all_photos(
    customer_id: int | None = None,
    pattern_id: uuid.UUID | None = None,
    visibility: PhotoVisibility | None = None,
    photo_kind: PhotoKind | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    stmt = select(ProgressPhoto).options(joinedload(ProgressPhoto.customer))
    if customer_id is not None:
        stmt = stmt.where(ProgressPhoto.customer_id == customer_id)
    if pattern_id is not None:
        stmt = stmt.where(ProgressPhoto.pattern_id == pattern_id)
    if visibility is not None:
        stmt = stmt.where(ProgressPhoto.visibility == visibility)
    if photo_kind is not None:
        stmt = stmt.where(ProgressPhoto.photo_kind == photo_kind)

    stmt = stmt.order_by(desc(ProgressPhoto.created_at)).limit(limit)
    res = await db.execute(stmt)
    photos = res.scalars().all()

    audit_logger.warning(
        "ADMIN_PHOTO_AUDIT admin_id=%s filter_customer_id=%s filter_pattern_id=%s filter_visibility=%s filter_photo_kind=%s count=%s",
        admin_customer.id,
        customer_id,
        pattern_id,
        visibility.value if visibility else None,
        photo_kind.value if photo_kind else None,
        len(photos),
    )

    return [
        _to_photo_out(
            p,
            storage,
            author_name=_member_byline(p.customer),
            uploader_email=p.customer.email if p.customer else None,
        )
        for p in photos
    ]


@router.get("/api/progress-photos/media/{storage_key:path}")
async def serve_progress_photo_media(
    storage_key: str,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    res = await db.execute(select(ProgressPhoto).where(ProgressPhoto.storage_key == storage_key))
    photo = res.scalar_one_or_none()

    admin = is_admin_customer(customer)
    is_owner = photo is not None and photo.customer_id == customer.id
    is_approved_public = (
        photo is not None
        and photo.visibility == PhotoVisibility.PUBLIC
        and photo.moderation_status == ModerationStatus.APPROVED
    )

    is_accessible_pattern_media = False
    if not (is_owner or admin or is_approved_public):
        patterns_res = await db.execute(select(Pattern))
        for p in patterns_res.scalars().all():
            if not can_access_pattern(customer, p):
                continue
            profile_key = getattr(p, "effective_profile_photo_key", None)
            gallery_keys = getattr(p, "effective_gallery_photo_keys", None) or []
            if storage_key == profile_key or storage_key in gallery_keys:
                is_accessible_pattern_media = True
                break

    if not (is_owner or admin or is_approved_public or is_accessible_pattern_media):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    if admin and not is_owner and not is_approved_public and not is_accessible_pattern_media:
        audit_logger.warning(
            "ADMIN_PRIVATE_MEDIA_VIEW admin_id=%s photo_id=%s owner_id=%s visibility=%s",
            customer.id,
            photo.id if photo else None,
            photo.customer_id if photo else None,
            photo.visibility.value if photo else None,
        )

    if isinstance(storage, LocalDevPhotoStorage):
        file_path = storage._resolve_safe(storage_key)
        if not file_path.exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File missing on disk")
        return FileResponse(
            path=file_path,
            media_type="image/webp",
            headers={"Cache-Control": "private, max-age=300"},
        )

    presigned_url = storage.generate_read_url(storage_key, expires_in=PRESIGNED_URL_TTL_SECONDS)
    if presigned_url.startswith(("http://", "https://")):
        return RedirectResponse(url=presigned_url, status_code=307)

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Media streaming is not configured for this storage backend.",
    )


@router.post("/api/me/gallery-nickname")
async def update_my_gallery_nickname(
    payload: GalleryNicknameRequest,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    cleaned_nickname = (payload.community_nickname or "").strip() or None

    if payload.show_nickname_in_gallery and not cleaned_nickname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a visual nickname before enabling gallery nickname display.",
        )

    customer.community_nickname = cleaned_nickname
    customer.show_nickname_in_gallery = payload.show_nickname_in_gallery

    db.add(customer)
    await db.commit()
    await db.refresh(customer)

    return {
        "community_nickname": customer.community_nickname,
        "show_nickname_in_gallery": customer.show_nickname_in_gallery,
        "preview_byline": customer.gallery_byline(is_uploader_admin=is_admin_customer(customer)),
    }
