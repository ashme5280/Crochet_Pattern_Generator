import os
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from database import get_db
from models.customer import PatternProgress, ShopifyCustomer
from models.pattern import Pattern

router = APIRouter()

SESSION_COOKIE_NAME = "ashme5280_pattern_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 14  # 14 days
SECRET_KEY = os.environ.get("PATTERN_SESSION_SECRET", "dev-only-change-in-production")
IS_PROD = os.environ.get("APP_ENV", "development").lower() == "production"

signer = URLSafeTimedSerializer(SECRET_KEY, salt="shopify-pattern-session")


class ShopifyLoginCallbackPayload(BaseModel):
    """Populated after server-side Shopify Customer Account OAuth code exchange."""

    shopify_customer_gid: str = Field(..., min_length=5, max_length=128)
    email: str | None = None
    display_name: str | None = None


class ProgressSyncPayload(BaseModel):
    completed_rows: dict[str, bool] = Field(default_factory=dict)
    row_stitches_done: dict[str, int] = Field(default_factory=dict)
    custom_palette: dict[str, Any] = Field(default_factory=dict)
    ui_state: dict[str, Any] = Field(default_factory=dict)


class SupplyOverrideItem(BaseModel):
    id: str | None = None
    item_type: Literal["yarn", "hook", "notion"] = "yarn"
    name: str = Field(..., min_length=1, max_length=255)
    color_code: str | None = Field(default=None, max_length=64)
    pill_color: str | None = Field(default=None, max_length=64)
    yarn_weight: str | None = Field(default=None, max_length=64)
    quantity: float | None = None
    unit: str | None = Field(default=None, max_length=32)


class PatternAdminOverrideRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    designer: str | None = Field(default=None, max_length=255)
    pattern_note: str | None = None
    color_labels: dict[str, str | dict[str, Any]] | None = None
    supplies: list[SupplyOverrideItem] | None = None
    clear_keys: list[
        Literal["title", "designer", "pattern_note", "color_labels", "supplies"]
    ] = Field(default_factory=list)


def set_customer_session_cookie(response: Response, customer_id: int) -> None:
    token = signer.dumps({"cid": customer_id})
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=IS_PROD,
        samesite="none" if IS_PROD else "lax",
        path="/",
    )


def get_current_customer(
    request: Request,
    db: Session = Depends(get_db),
) -> ShopifyCustomer:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")

    try:
        data = signer.loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except (SignatureExpired, BadSignature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        )

    customer_id = data.get("cid")
    if not isinstance(customer_id, int):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed session")

    customer = db.get(ShopifyCustomer, customer_id)
    if not customer:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Customer not found")

    return customer


def require_admin(
    customer: ShopifyCustomer = Depends(get_current_customer),
) -> ShopifyCustomer:
    if not customer or not getattr(customer, "is_admin", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return customer


def get_catalog_pattern_or_404(
    pattern_id: uuid.UUID,
    customer: ShopifyCustomer,
    db: Session,
) -> Pattern:
    stmt = (
        select(Pattern)
        .options(selectinload(Pattern.supplies))
        .where(Pattern.id == pattern_id)
    )
    pattern = db.scalar(stmt)
    if not pattern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pattern not found")

    is_admin = bool(getattr(customer, "is_admin", False))
    if not pattern.is_published and not is_admin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pattern not found")

    return pattern


@router.post("/auth/shopify/complete")
def complete_shopify_login(
    payload: ShopifyLoginCallbackPayload,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Call this internally from your OAuth callback handler ONLY after verifying
    the authorization code/token directly with Shopify's Customer Account endpoints.
    Never let an unauthenticated browser POST an arbitrary shopify_customer_gid directly.
    """
    stmt = select(ShopifyCustomer).where(
        ShopifyCustomer.shopify_customer_gid == payload.shopify_customer_gid
    )
    customer = db.scalar(stmt)
    now = datetime.now(timezone.utc)

    if customer is None:
        customer = ShopifyCustomer(
            shopify_customer_gid=payload.shopify_customer_gid,
            email=payload.email,
            display_name=payload.display_name,
            last_login_at=now,
        )
        db.add(customer)
    else:
        if payload.email:
            customer.email = payload.email
        if payload.display_name:
            customer.display_name = payload.display_name
        customer.last_login_at = now

    db.commit()
    db.refresh(customer)
    set_customer_session_cookie(response, customer.id)

    return {
        "authenticated": True,
        "customer_id": customer.id,
        "display_name": customer.display_name,
        "is_admin": bool(getattr(customer, "is_admin", False)),
    }


@router.post("/auth/logout")
def logout_customer(response: Response):
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"authenticated": False}


@router.get("/api/me/patterns")
def list_my_patterns(
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    is_admin = bool(getattr(customer, "is_admin", False))
    stmt = select(Pattern).order_by(Pattern.created_at.desc())
    if not is_admin:
        stmt = stmt.where(Pattern.is_published.is_(True))

    patterns = db.scalars(stmt).all()
    return {
        "customer_id": customer.id,
        "patterns": [
            {
                "id": str(p.id),
                "title": p.effective_title,
                "designer": p.effective_designer,
                "source_pdf_filename": p.source_pdf_filename,
                "created_at": p.created_at.isoformat(),
            }
            for p in patterns
        ],
    }


@router.get("/api/patterns/{pattern_id}/progress")
def get_pattern_progress(
    pattern_id: uuid.UUID,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    get_catalog_pattern_or_404(pattern_id, customer, db)

    stmt = select(PatternProgress).where(
        PatternProgress.pattern_id == pattern_id,
        PatternProgress.customer_id == customer.id,
    )
    record = db.scalar(stmt)
    if not record:
        return {
            "pattern_id": str(pattern_id),
            "completed_rows": {},
            "row_stitches_done": {},
            "custom_palette": {},
            "ui_state": {},
        }

    return {
        "pattern_id": str(pattern_id),
        "completed_rows": record.completed_rows,
        "row_stitches_done": record.row_stitches_done,
        "custom_palette": record.custom_palette,
        "ui_state": record.ui_state,
        "updated_at": record.updated_at.isoformat(),
    }


@router.put("/api/patterns/{pattern_id}/progress")
def upsert_pattern_progress(
    pattern_id: uuid.UUID,
    payload: ProgressSyncPayload,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    get_catalog_pattern_or_404(pattern_id, customer, db)

    stmt = select(PatternProgress).where(
        PatternProgress.pattern_id == pattern_id,
        PatternProgress.customer_id == customer.id,
    )
    record = db.scalar(stmt)
    now = datetime.now(timezone.utc)

    if record is None:
        record = PatternProgress(
            pattern_id=pattern_id,
            customer_id=customer.id,
            completed_rows=payload.completed_rows,
            row_stitches_done=payload.row_stitches_done,
            custom_palette=payload.custom_palette,
            ui_state=payload.ui_state,
            updated_at=now,
        )
        db.add(record)
    else:
        record.completed_rows = payload.completed_rows
        record.row_stitches_done = payload.row_stitches_done
        record.custom_palette = payload.custom_palette
        record.ui_state = payload.ui_state
        record.updated_at = now

    db.commit()
    db.refresh(record)

    return {
        "status": "saved",
        "pattern_id": str(pattern_id),
        "updated_at": record.updated_at.isoformat(),
    }


@router.patch("/api/admin/patterns/{pattern_id}/overrides")
def update_pattern_admin_overrides(
    pattern_id: uuid.UUID,
    payload: PatternAdminOverrideRequest,
    db: Session = Depends(get_db),
    admin_customer: ShopifyCustomer = Depends(require_admin),
):
    stmt = (
        select(Pattern)
        .options(selectinload(Pattern.supplies))
        .where(Pattern.id == pattern_id)
    )
    pattern = db.scalar(stmt)
    if not pattern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pattern not found")

    overrides: dict[str, Any] = dict(pattern.admin_overrides or {})

    for key in payload.clear_keys:
        overrides.pop(key, None)

    if payload.title is not None:
        overrides["title"] = payload.title.strip()
    if payload.designer is not None:
        cleaned = payload.designer.strip()
        overrides["designer"] = cleaned or None
    if payload.pattern_note is not None:
        overrides["pattern_note"] = payload.pattern_note

    if payload.color_labels is not None:
        existing_labels: dict[str, Any] = dict(overrides.get("color_labels") or {})
        for orig_name, val in payload.color_labels.items():
            if isinstance(val, str):
                trimmed = val.strip()
                if trimmed:
                    existing_labels[orig_name] = trimmed
                else:
                    existing_labels.pop(orig_name, None)
            elif isinstance(val, dict):
                existing_labels[orig_name] = {
                    **(
                        existing_labels.get(orig_name)
                        if isinstance(existing_labels.get(orig_name), dict)
                        else {}
                    ),
                    **val,
                }
        if existing_labels:
            overrides["color_labels"] = existing_labels
        else:
            overrides.pop("color_labels", None)

    if payload.supplies is not None:
        overrides["supplies"] = [item.model_dump() for item in payload.supplies]

    pattern.admin_overrides = overrides
    pattern.updated_by_admin_id = admin_customer.id
    flag_modified(pattern, "admin_overrides")

    db.add(pattern)
    db.commit()
    db.refresh(pattern)

    return {
        "pattern_id": str(pattern.id),
        "title": pattern.effective_title,
        "designer": pattern.effective_designer,
        "pattern_note": pattern.effective_pattern_note,
        "colors": pattern.effective_colors,
        "supplies": pattern.effective_supplies,
        "admin_overrides": pattern.admin_overrides,
        "updated_by_admin_id": pattern.updated_by_admin_id,
    }
