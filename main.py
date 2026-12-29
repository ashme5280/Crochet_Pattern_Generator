from dotenv import load_dotenv
load_dotenv()

from typing import Any
import json
import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import flag_modified
from starlette.middleware.sessions import SessionMiddleware

from app.routers import yarn_proxy
from database import get_db
from models.customer import (
    ModerationStatus,
    PatternProgress,
    PhotoVisibility,
    ProgressPhoto,
    ShopifyCustomer,
)
from models.pattern import Pattern, build_pattern_orm
from routers import pattern_admin, progress_photos, support_access
from routers.pattern_admin import media_router as pattern_media_router, router as pattern_admin_router
from routers.proxy_guards import require_direct_admin
from routers.shopify_auth import (
    APPSTLE_MEMBER_TAGS,
    SESSION_TTL,
    can_access_pattern,
    get_current_customer,
    get_optional_customer,
    get_view_context,
    is_admin_customer,
    redis,
    router as auth_router,
    sanitize_redirect_target,
)
from schemas.pattern_ast import Terminology
from services.pdf_exporter import (
    apply_admin_overrides_to_compiled,
    render_customized_pattern_pdf,
)
from services.pdf_parser import parse_pdf_with_cache
from services.progress_photo_storage import PhotoStorageBackend, get_photo_storage
from services.repository import get_pattern_ast
from services.pattern_compiler import Handedness, RenderConfig, compile_pattern

logger = logging.getLogger(__name__)
IS_PROD = os.environ.get("APP_ENV", "development").lower() == "production"


class YarnSwatchSnapshot(BaseModel):
    model_config = ConfigDict(extra="allow")

    brand: str | None = None
    line: str | None = None
    colorway: str | None = None
    weight: str | int | float | None = None
    skein_yards: int | float | None = None
    skein_grams: int | float | None = None


class PaletteEntry(BaseModel):
    model_config = ConfigDict(extra="allow")

    bg: str | None = None
    text: str | None = None
    source: str | None = None
    yarn_id: int | str | None = None
    snapshot: YarnSwatchSnapshot | dict[str, Any] | None = None


class ProgressPayload(BaseModel):
    completed_rows: dict[str, bool] = Field(default_factory=dict)
    row_stitches_done: dict[str, int] = Field(default_factory=dict)
    custom_palette: dict[str, PaletteEntry | str] = Field(default_factory=dict)
    ui_state: dict[str, Any] = Field(default_factory=dict)


class ProgressResponse(ProgressPayload):
    updated_at: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await redis.aclose()


app = FastAPI(title="Crochet Pattern Customizer", lifespan=lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_SECRET"],
    session_cookie="patterns_session",
    https_only=IS_PROD,  # False on http://127.0.0.1:8000, True on https://patterns.ashme5280.com
    same_site="lax",
    max_age=SESSION_TTL,
)

app.include_router(auth_router)
app.include_router(pattern_admin_router)
app.include_router(pattern_media_router)
app.include_router(progress_photos.router)
app.include_router(support_access.router)
app.include_router(yarn_proxy.router)


BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
if (BASE_DIR / "static").exists():
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


def _resolve_original_pdf_key(db_pattern: Pattern, pattern_id: uuid.UUID) -> str | None:
    direct = getattr(db_pattern, "original_pdf_key", None)
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    overrides = getattr(db_pattern, "admin_overrides", None)
    if isinstance(overrides, dict):
        override_key = overrides.get("original_pdf_key")
        if isinstance(override_key, str) and override_key.strip():
            return override_key.strip()
    return None


def _resolve_original_pdf_filename(db_pattern: Pattern, pattern_id: uuid.UUID) -> str:
    overrides = getattr(db_pattern, "admin_overrides", None)
    raw_name = (
        overrides.get("original_pdf_filename")
        if isinstance(overrides, dict)
        else None
    ) or getattr(db_pattern, "source_filename", None) or f"{db_pattern.title or pattern_id}_original.pdf"
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw_name)).strip("._") or "pattern_original.pdf"
    return safe if safe.lower().endswith(".pdf") else f"{safe}.pdf"


def _extract_admin_qa_checklist(overrides: object, *, is_admin: bool) -> dict[str, Any]:
    if not is_admin or not isinstance(overrides, dict):
        return {"hidden": False, "items": {}}
    raw_qa = overrides.get("qa_checklist")
    if not isinstance(raw_qa, dict):
        return {"hidden": False, "items": {}}
    raw_items = raw_qa.get("items")
    items = (
        {str(k): bool(v) for k, v in raw_items.items()}
        if isinstance(raw_items, dict)
        else {}
    )
    return {
        "hidden": bool(raw_qa.get("hidden", False)),
        "items": items,
    }


def _resolve_profile_photo_key(db_pattern: Pattern) -> str | None:
    raw = getattr(db_pattern, "effective_profile_photo_key", None)
    key = raw() if callable(raw) else raw
    if isinstance(key, str) and key.strip():
        return key.strip()
    return None


def extract_youtube_video_id(raw_url: str | None) -> tuple[str | None, int]:
    if not raw_url:
        return None, 0
    text = raw_url.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", text):
        return text, 0

    parsed = urlparse(text if "://" in text else f"https://{text}")
    host = (parsed.netloc or "").lower().removeprefix("www.")
    qs = parse_qs(parsed.query)
    start_raw = (qs.get("t") or qs.get("start") or ["0"])[0]
    start_sec = int(re.sub(r"\D", "", start_raw) or "0")

    video_id = None
    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/", 1)[0] or None
    elif host in {"youtube.com", "m.youtube.com", "youtube-nocookie.com"}:
        if parsed.path == "/watch":
            video_id = (qs.get("v") or [None])[0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in {"embed", "shorts", "live", "v"}:
                video_id = parts[1]

    if video_id and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return video_id, start_sec
    return None, 0


def _normalize_tutorials(raw_tutorials: object) -> list[dict[str, object]]:
    if not isinstance(raw_tutorials, list):
        return []
    normalized: list[dict[str, object]] = []
    for idx, item in enumerate(raw_tutorials, start=1):
        if not isinstance(item, dict):
            continue
        raw_source = item.get("url") or item.get("youtube_url") or item.get("youtube_id")
        vid_id, start_sec = extract_youtube_video_id(str(raw_source) if raw_source else None)
        if not vid_id:
            continue
        raw_start = item.get("start_sec")
        if isinstance(raw_start, (int, float)) and raw_start > 0:
            start_sec = int(raw_start)
        title = str(item.get("title") or f"Tutorial {idx}").strip() or f"Tutorial {idx}"
        normalized.append(
            {
                "title": title,
                "url": str(item.get("url") or f"https://www.youtube.com/watch?v={vid_id}").strip(),
                "youtube_id": vid_id,
                "start_sec": start_sec,
                "hidden": bool(item.get("hidden", False)),
            }
        )
    return normalized


async def _get_library_tutorial() -> dict[str, object] | None:
    raw_lib = await redis.get("site:library_tutorial")
    lib_cfg: dict[str, object] = {}
    if raw_lib:
        try:
            parsed = json.loads(raw_lib)
            if isinstance(parsed, dict):
                lib_cfg = parsed
        except Exception:
            lib_cfg = {}

    lib_url = (str(lib_cfg.get("url") or "") or os.environ.get("LIBRARY_TUTORIAL_URL") or "").strip()
    lib_vid_id, lib_start_sec = extract_youtube_video_id(lib_url)
    if lib_vid_id and not bool(lib_cfg.get("hidden", False)):
        return {
            "title": (str(lib_cfg.get("title") or "How to Use the Pattern Customizer")).strip(),
            "url": lib_url,
            "youtube_id": lib_vid_id,
            "start_sec": lib_start_sec,
        }
    return None


def _optional_float(val: str | None) -> float | None:
    """Convert empty HTML form strings to None so CYC defaults trigger cleanly."""
    if val is None or val.strip() == "":
        return None
    return float(val)


def _parse_optional_hook(raw: str | float | None) -> float | None:
    """Reject <= 0 hook sizes as None and clamp valid sizes to [0.25, 35.0] mm."""
    if raw is None or str(raw).strip() == "":
        return None
    val = float(raw)
    if val <= 0:
        return None
    return max(0.25, min(35.0, val))


def _build_render_config(
    terminology: Terminology,
    handedness: Handedness,
    target_yarn_weight: str | None,
    target_hook_mm: str | None,
    user_gauge_sts: str | None,
    user_gauge_rows: str | None,
    user_swatch_size_inches: float,
) -> RenderConfig:
    return RenderConfig(
        terminology=terminology,
        handedness=handedness,
        target_yarn_weight=target_yarn_weight or None,
        target_hook_mm=_parse_optional_hook(target_hook_mm),
        user_gauge_sts=_optional_float(user_gauge_sts),
        user_gauge_rows=_optional_float(user_gauge_rows),
        user_swatch_size_inches=user_swatch_size_inches,
    )


async def _get_accessible_pattern_or_404(
    db: AsyncSession,
    pattern_id: uuid.UUID,
    customer: ShopifyCustomer,
    *,
    load_supplies: bool = False,
) -> Pattern:
    stmt = select(Pattern).where(Pattern.id == pattern_id)
    if load_supplies:
        stmt = stmt.options(selectinload(Pattern.supplies))
    result = await db.execute(stmt)
    db_pattern = result.scalar_one_or_none()
    if db_pattern is None:
        raise HTTPException(status_code=404, detail="Pattern not found.")
    if not can_access_pattern(customer, db_pattern):
        raise HTTPException(
            status_code=403,
            detail="An active ashme5280 membership or matching pattern purchase is required to access this pattern.",
        )
    return db_pattern


@app.get("/", response_class=HTMLResponse)
async def index(
    request: Request,
    customer: ShopifyCustomer | None = Depends(get_optional_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    """Show sign-in landing if logged out, or list published catalog patterns (all patterns for Admin)."""
    library_tutorial = await _get_library_tutorial()

    if customer is None:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "patterns": [],
                "profile_photo_urls": {},
                "accessible_pattern_ids": set(),
                "customer": None,
                "actual_is_admin": False,
                "view_as": "free",
                "effective_is_member": False,
                "is_admin": False,
                "pending_photo_count": 0,
                "library_tutorial": library_tutorial,
            },
        )

    view_ctx = await get_view_context(request, customer)
    actual_admin = bool(view_ctx["actual_is_admin"])
    effective_admin = bool(view_ctx["effective_is_admin"])
    view_as = str(view_ctx["view_as"])

    stmt = select(Pattern).order_by(Pattern.created_at.desc())
    if not actual_admin:
        stmt = stmt.where(Pattern.is_published.is_(True))

    result = await db.execute(stmt)
    patterns = result.scalars().all()

    profile_photo_urls: dict[str, str] = {}
    for p in patterns:
        photo_key = _resolve_profile_photo_key(p)
        if photo_key:
            try:
                url = storage.generate_read_url(photo_key)
                if url:
                    profile_photo_urls[str(p.id)] = url
            except Exception:
                logger.warning("Failed to generate thumbnail URL for pattern %s", p.id)

    pending_photo_count = 0
    if actual_admin:
        count_stmt = select(func.count(ProgressPhoto.id)).where(
            ProgressPhoto.visibility == PhotoVisibility.PUBLIC,
            ProgressPhoto.moderation_status == ModerationStatus.PENDING,
        )
        pending_photo_count = int((await db.execute(count_stmt)).scalar_one() or 0)

    customer_tags = set(getattr(customer, "shopify_tags", set()) or set())
    if customer.membership_tier:
        customer_tags.add(customer.membership_tier.strip().lower())

    is_member = (
        bool(customer.is_active_member)
        or bool(customer_tags & {"the-knotty-club", *APPSTLE_MEMBER_TAGS})
    )

    accessible_pattern_ids = set()
    for p in patterns:
        if effective_admin and view_as == "admin":
            accessible_pattern_ids.add(p.id)
            continue
        if not p.is_published:
            continue

        req_tag = (p.required_tier or "").strip().lower()

        if not req_tag:
            accessible_pattern_ids.add(p.id)
        elif req_tag.startswith("sku-"):
            if req_tag in customer_tags:
                accessible_pattern_ids.add(p.id)
        elif view_as in ("member", "admin"):
            if is_member or view_as == "member":
                accessible_pattern_ids.add(p.id)

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "patterns": patterns,
            "profile_photo_urls": profile_photo_urls,
            "accessible_pattern_ids": accessible_pattern_ids,
            "customer": customer,
            "actual_is_admin": actual_admin,
            "view_as": view_as,
            "effective_is_member": view_ctx["effective_is_member"],
            "is_admin": effective_admin,
            "pending_photo_count": pending_photo_count,
            "library_tutorial": library_tutorial,
        },
    )


@app.post("/patterns/upload")
async def upload_pattern(
    file: UploadFile = File(...),
    refresh: bool = Form(False),
    skip_parse: bool = Form(False),
    required_tier: str | None = Form(None),
    pattern_id: uuid.UUID | None = Form(None),
    customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    """Admin-only: Upload original PDF to R2 (optionally skipping AST parsing) and save as draft."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a valid .pdf file.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Invalid PDF header.")

    if pattern_id is not None:
        result = await db.execute(select(Pattern).where(Pattern.id == pattern_id))
        db_pattern = result.scalar_one_or_none()
        if db_pattern is None:
            raise HTTPException(status_code=404, detail="Pattern not found.")

        pdf_key = f"patterns/{pattern_id}/original.pdf"
        if hasattr(storage, "upload_bytes"):
            await storage.upload_bytes(pdf_key, pdf_bytes, content_type="application/pdf")

        if hasattr(db_pattern, "original_pdf_key"):
            db_pattern.original_pdf_key = pdf_key
        overrides = dict(getattr(db_pattern, "admin_overrides", None) or {})
        overrides["original_pdf_key"] = pdf_key
        overrides["original_pdf_filename"] = file.filename
        db_pattern.admin_overrides = overrides
        flag_modified(db_pattern, "admin_overrides")

        db_pattern.source_filename = file.filename
        if required_tier is not None and required_tier.strip():
            db_pattern.required_tier = required_tier.strip()

        if not skip_parse and refresh:
            try:
                parsed_doc = await parse_pdf_with_cache(pdf_bytes, force_refresh=True)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

            rebuilt = build_pattern_orm(parsed_doc, source_filename=file.filename)
            if hasattr(db_pattern, "ast_json"):
                db_pattern.ast_json = getattr(rebuilt, "ast_json", None)
            if hasattr(db_pattern, "compiled_colors") and hasattr(rebuilt, "compiled_colors"):
                db_pattern.compiled_colors = rebuilt.compiled_colors
            if hasattr(db_pattern, "sections") and hasattr(rebuilt, "sections"):
                db_pattern.sections = rebuilt.sections

        await db.commit()
        await db.refresh(db_pattern)
        return RedirectResponse(url=f"/patterns/{db_pattern.id}", status_code=303)

    if skip_parse:
        raise HTTPException(
            status_code=400,
            detail="Provide pattern_id to attach an unparsed original PDF to an existing pattern.",
        )

    try:
        parsed_doc = await parse_pdf_with_cache(pdf_bytes, force_refresh=refresh)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    db_pattern = build_pattern_orm(parsed_doc, source_filename=file.filename)
    db_pattern.is_published = False
    db_pattern.required_tier = (required_tier or "").strip() or None

    db.add(db_pattern)
    await db.flush()

    pdf_key = f"patterns/{db_pattern.id}/original.pdf"
    if hasattr(storage, "upload_bytes"):
        await storage.upload_bytes(pdf_key, pdf_bytes, content_type="application/pdf")
    if hasattr(db_pattern, "original_pdf_key"):
        db_pattern.original_pdf_key = pdf_key
    overrides = dict(getattr(db_pattern, "admin_overrides", None) or {})
    overrides["original_pdf_key"] = pdf_key
    overrides["original_pdf_filename"] = file.filename
    db_pattern.admin_overrides = overrides
    flag_modified(db_pattern, "admin_overrides")

    await db.commit()
    await db.refresh(db_pattern)

    return RedirectResponse(url=f"/patterns/{db_pattern.id}", status_code=303)


@app.get("/patterns/{pattern_id}", response_class=HTMLResponse)
async def view_pattern(
    request: Request,
    pattern_id: uuid.UUID,
    terminology: Terminology = Terminology.US,
    handedness: Handedness = "right",
    target_yarn_weight: str | None = None,
    target_hook_mm: str | None = None,
    user_gauge_sts: str | None = None,
    user_gauge_rows: str | None = None,
    user_swatch_size_inches: float = 4.0,
    customer: ShopifyCustomer | None = Depends(get_optional_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    """Render a catalog pattern accessible to the signed-in member (or Admin)."""
    if customer is None:
        accept = (request.headers.get("accept") or "").lower()
        if "text/html" in accept or "application/xhtml+xml" in accept:
            raw_next = f"{request.url.path}?{request.url.query}" if request.url.query else request.url.path
            next_url = sanitize_redirect_target(raw_next)
            return RedirectResponse(
                url=f"/auth/shopify/login?next={quote(next_url, safe='/?=&')}",
                status_code=303,
            )
        raise HTTPException(status_code=401, detail="Not signed in")

    db_pattern = await _get_accessible_pattern_or_404(
        db, pattern_id, customer, load_supplies=True
    )
    pattern_ast = await get_pattern_ast(db, pattern_id)
    if pattern_ast is None:
        raise HTTPException(status_code=404, detail="Pattern not found.")

    config = _build_render_config(
        terminology=terminology,
        handedness=handedness,
        target_yarn_weight=target_yarn_weight,
        target_hook_mm=target_hook_mm,
        user_gauge_sts=user_gauge_sts,
        user_gauge_rows=user_gauge_rows,
        user_swatch_size_inches=user_swatch_size_inches,
    )
    compiled = compile_pattern(pattern_ast, config)

    profile_key = _resolve_profile_photo_key(db_pattern)
    profile_photo_url = storage.generate_read_url(profile_key) if profile_key else None

    gallery_keys = getattr(db_pattern, "effective_gallery_photo_keys", None) or []
    pattern_gallery_photos = [
        {
            "storage_key": key,
            "image_url": storage.generate_read_url(key),
        }
        for key in gallery_keys
    ]

    original_pdf_key = _resolve_original_pdf_key(db_pattern, pattern_id)
    if not original_pdf_key:
        candidate_key = f"patterns/{pattern_id}/original.pdf"
        if hasattr(storage, "object_exists") and await storage.object_exists(candidate_key):
            original_pdf_key = candidate_key

    overrides = getattr(db_pattern, "admin_overrides", None) or {}
    raw_tutorials = (
        getattr(db_pattern, "effective_tutorials", None)
        or (overrides.get("tutorials") if isinstance(overrides, dict) else None)
        or getattr(db_pattern, "tutorials_json", None)
        or getattr(db_pattern, "tutorials", None)
        or []
    )
    all_tutorials = _normalize_tutorials(raw_tutorials)
    visible_tutorials = [t for t in all_tutorials if not t.get("hidden")]

    view_ctx = await get_view_context(request, customer)
    is_admin = bool(view_ctx["effective_is_admin"])
    qa_checklist = _extract_admin_qa_checklist(overrides, is_admin=is_admin)

    return templates.TemplateResponse(
        request=request,
        name="pattern_view.html",
        context={
            "pattern_id": pattern_id,
            "pattern": compiled,
            "config": config,
            "customer": customer,
            "actual_is_admin": view_ctx["actual_is_admin"],
            "view_as": view_ctx["view_as"],
            "effective_is_member": view_ctx["effective_is_member"],
            "is_admin": is_admin,
            "is_published": bool(db_pattern.is_published),
            "qa_checklist": qa_checklist,
            "has_original_pdf": bool(original_pdf_key),
            "effective_title": db_pattern.effective_title,
            "effective_designer": db_pattern.effective_designer or "Unknown",
            "effective_pattern_note": db_pattern.effective_pattern_note or "",
            "effective_colors": db_pattern.effective_colors,
            "effective_supplies": db_pattern.effective_supplies,
            "profile_photo_url": profile_photo_url,
            "pattern_gallery_photos": pattern_gallery_photos,
            "effective_tutorials": all_tutorials,
            "pattern_tutorials": visible_tutorials,
            "all_tutorials": all_tutorials,
            "visible_tutorials": visible_tutorials,
        },
    )


@app.get("/patterns/{pattern_id}/pdf")
async def download_pattern_pdf(
    pattern_id: uuid.UUID,
    terminology: Terminology = Terminology.US,
    handedness: Handedness = "right",
    target_yarn_weight: str | None = None,
    target_hook_mm: str | None = None,
    user_gauge_sts: str | None = None,
    user_gauge_rows: str | None = None,
    user_swatch_size_inches: float = 4.0,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Export the customized pattern and scaled supplies as a printable PDF."""
    db_pattern = await _get_accessible_pattern_or_404(
        db, pattern_id, customer, load_supplies=True
    )
    pattern_ast = await get_pattern_ast(db, pattern_id)
    if pattern_ast is None:
        raise HTTPException(status_code=404, detail="Pattern not found.")

    config = _build_render_config(
        terminology=terminology,
        handedness=handedness,
        target_yarn_weight=target_yarn_weight,
        target_hook_mm=target_hook_mm,
        user_gauge_sts=user_gauge_sts,
        user_gauge_rows=user_gauge_rows,
        user_swatch_size_inches=user_swatch_size_inches,
    )
    compiled = compile_pattern(pattern_ast, config)
    compiled_with_overrides = apply_admin_overrides_to_compiled(compiled, db_pattern)
    pdf_bytes = render_customized_pattern_pdf(compiled_with_overrides, config)

    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", compiled_with_overrides.title).strip("_") or "pattern"
    filename = f"{safe_slug}_{config.terminology.value}_{config.handedness}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/patterns/{pattern_id}/original-pdf")
async def download_original_pattern_pdf(
    pattern_id: uuid.UUID,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
    storage: PhotoStorageBackend = Depends(get_photo_storage),
):
    """Download the admin-uploaded original PDF for patterns the user can access."""
    db_pattern = await _get_accessible_pattern_or_404(db, pattern_id, customer)
    pdf_key = _resolve_original_pdf_key(db_pattern, pattern_id) or f"patterns/{pattern_id}/original.pdf"
    filename = _resolve_original_pdf_filename(db_pattern, pattern_id)

    if hasattr(storage, "download_bytes"):
        try:
            pdf_bytes = await storage.download_bytes(pdf_key)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail="No original PDF has been uploaded for this pattern.",
            ) from exc
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    pdf_url = storage.generate_read_url(pdf_key)
    return RedirectResponse(url=pdf_url, status_code=307)


@app.post("/api/patterns/{pattern_id}/compile")
async def api_compile_pattern(
    pattern_id: uuid.UUID,
    config: RenderConfig,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """JSON endpoint for live frontend updates when toggling US/UK, handedness, or swatch gauge."""
    await _get_accessible_pattern_or_404(db, pattern_id, customer)
    pattern_ast = await get_pattern_ast(db, pattern_id)
    if pattern_ast is None:
        raise HTTPException(status_code=404, detail="Pattern not found.")

    return compile_pattern(pattern_ast, config)


@app.post("/patterns/{pattern_id}/delete")
async def delete_pattern(
    pattern_id: uuid.UUID,
    customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin-only: Remove a pattern from the shared catalog."""
    db_pattern = await _get_accessible_pattern_or_404(db, pattern_id, customer)
    await db.delete(db_pattern)
    await db.commit()
    return RedirectResponse(url="/", status_code=303)


@app.post("/api/admin/patterns/{pattern_id}/publish")
async def toggle_pattern_publish(
    pattern_id: uuid.UUID,
    customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin-only: Toggle whether a pattern is published (visible to free/members)."""
    result = await db.execute(select(Pattern).where(Pattern.id == pattern_id))
    db_pattern = result.scalar_one_or_none()
    if db_pattern is None:
        raise HTTPException(status_code=404, detail="Pattern not found.")
    db_pattern.is_published = not bool(db_pattern.is_published)
    await db.commit()
    return {"id": str(db_pattern.id), "is_published": db_pattern.is_published}


@app.get("/api/patterns/{pattern_id}/progress", response_model=ProgressResponse)
async def get_pattern_progress(
    pattern_id: uuid.UUID,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Fetch saved row completions, stitch counts, and custom yarn colors for this customer."""
    await _get_accessible_pattern_or_404(db, pattern_id, customer)

    stmt = select(PatternProgress).where(
        PatternProgress.pattern_id == pattern_id,
        PatternProgress.customer_id == customer.id,
    )
    result = await db.execute(stmt)
    record = result.scalar_one_or_none()
    logger.debug(
        "[PROGRESS GET] pattern_id=%s customer_id=%s has_record=%s",
        pattern_id,
        customer.id,
        record is not None,
    )

    if record is None:
        return ProgressResponse()

    return ProgressResponse(
        completed_rows=record.completed_rows,
        row_stitches_done=record.row_stitches_done,
        custom_palette=record.custom_palette,
        ui_state=record.ui_state,
        updated_at=record.updated_at.isoformat(),
    )


@app.put("/api/patterns/{pattern_id}/progress", response_model=ProgressResponse)
async def save_pattern_progress(
    pattern_id: uuid.UUID,
    payload: ProgressPayload,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Upsert row completions, stitch counts, and custom yarn colors into PostgreSQL."""
    await _get_accessible_pattern_or_404(db, pattern_id, customer)

    stmt = select(PatternProgress).where(
        PatternProgress.pattern_id == pattern_id,
        PatternProgress.customer_id == customer.id,
    )
    result = await db.execute(stmt)
    record = result.scalar_one_or_none()

    serialized_palette = {
        k: (v.model_dump(mode="json") if isinstance(v, PaletteEntry) else v)
        for k, v in payload.custom_palette.items()
    }

    if record is None:
        record = PatternProgress(
            pattern_id=pattern_id,
            customer_id=customer.id,
            completed_rows=payload.completed_rows,
            row_stitches_done=payload.row_stitches_done,
            custom_palette=serialized_palette,
            ui_state=payload.ui_state,
        )
        db.add(record)
    else:
        record.completed_rows = payload.completed_rows
        record.row_stitches_done = payload.row_stitches_done
        record.custom_palette = serialized_palette
        record.ui_state = payload.ui_state

    logger.debug(
        "[PROGRESS PUT] pattern_id=%s customer_id=%s palette_keys=%s",
        pattern_id,
        customer.id,
        list(payload.custom_palette.keys()),
    )
    await db.commit()
    await db.refresh(record)

    return ProgressResponse(
        completed_rows=record.completed_rows,
        row_stitches_done=record.row_stitches_done,
        custom_palette=record.custom_palette,
        ui_state=record.ui_state,
        updated_at=record.updated_at.isoformat(),
    )


class PatternProgressSummaryItem(BaseModel):
    done_rows: int = 0
    partial_sts: int = 0


@app.get("/api/progress/summary", response_model=dict[str, PatternProgressSummaryItem])
async def get_all_patterns_progress_summary(
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Return per-pattern completed row counts and in-progress stitches for the library badges."""
    stmt = select(PatternProgress).where(PatternProgress.customer_id == customer.id)
    result = await db.execute(stmt)
    records = result.scalars().all()

    summary: dict[str, PatternProgressSummaryItem] = {}
    for rec in records:
        completed = rec.completed_rows or {}
        stitches = rec.row_stitches_done or {}

        done_rows = sum(1 for v in completed.values() if v)
        partial_sts = sum(
            int(sts)
            for row_key, sts in stitches.items()
            if not completed.get(row_key) and isinstance(sts, (int, float)) and sts > 0
        )

        if done_rows > 0 or partial_sts > 0:
            summary[str(rec.pattern_id)] = PatternProgressSummaryItem(
                done_rows=done_rows,
                partial_sts=partial_sts,
            )

    return summary
