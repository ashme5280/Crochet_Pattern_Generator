import os
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.customer_pattern import (
    PatternProgressRecord,
    PatternRecord,
    ShopifyCustomer,
)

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
    custom_palette: dict = Field(default_factory=dict)
    ui_state: dict = Field(default_factory=dict)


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
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")

    customer_id = data.get("cid")
    if not isinstance(customer_id, int):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed session")

    customer = db.get(ShopifyCustomer, customer_id)
    if not customer:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Customer not found")

    return customer


def get_owned_pattern_or_404(
    pattern_id: str,
    customer: ShopifyCustomer,
    db: Session,
) -> PatternRecord:
    stmt = select(PatternRecord).where(
        PatternRecord.id == pattern_id,
        PatternRecord.owner_customer_id == customer.id,
    )
    pattern = db.scalar(stmt)
    if not pattern:
        # 404 avoids leaking whether a pattern_id exists under another account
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
    stmt = (
        select(PatternRecord)
        .where(PatternRecord.owner_customer_id == customer.id)
        .order_by(PatternRecord.updated_at.desc())
    )
    patterns = db.scalars(stmt).all()
    return {
        "customer_id": customer.id,
        "patterns": [
            {
                "id": p.id,
                "title": p.title,
                "source_filename": p.source_filename,
                "updated_at": p.updated_at.isoformat(),
            }
            for p in patterns
        ],
    }


@router.get("/api/patterns/{pattern_id}/progress")
def get_pattern_progress(
    pattern_id: str,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    get_owned_pattern_or_404(pattern_id, customer, db)

    stmt = select(PatternProgressRecord).where(
        PatternProgressRecord.pattern_id == pattern_id,
        PatternProgressRecord.customer_id == customer.id,
    )
    record = db.scalar(stmt)
    if not record:
        return {
            "pattern_id": pattern_id,
            "completed_rows": {},
            "row_stitches_done": {},
            "custom_palette": {},
            "ui_state": {},
        }

    return {
        "pattern_id": pattern_id,
        "completed_rows": record.completed_rows,
        "row_stitches_done": record.row_stitches_done,
        "custom_palette": record.custom_palette,
        "ui_state": record.ui_state,
        "updated_at": record.updated_at.isoformat(),
    }


@router.put("/api/patterns/{pattern_id}/progress")
def upsert_pattern_progress(
    pattern_id: str,
    payload: ProgressSyncPayload,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    get_owned_pattern_or_404(pattern_id, customer, db)

    stmt = select(PatternProgressRecord).where(
        PatternProgressRecord.pattern_id == pattern_id,
        PatternProgressRecord.customer_id == customer.id,
    )
    record = db.scalar(stmt)
    now = datetime.now(timezone.utc)

    if record is None:
        record = PatternProgressRecord(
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
        "pattern_id": pattern_id,
        "updated_at": record.updated_at.isoformat(),
    }
