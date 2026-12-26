import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.customer import PatternAccessRequest, ShopifyCustomer
from routers.proxy_guards import require_direct_admin
from routers.shopify_auth import get_current_customer

router = APIRouter(tags=["support-access"])

ALLOWED_STATUSES = {"unreviewed", "processed_confirmed", "processed_rejected"}


class PatternAccessRequestCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    purchase_source: str = Field(min_length=1, max_length=64)
    order_number: str = Field(min_length=1, max_length=128)
    notes: str | None = None
    customer_id: int | None = None
    status: str = "unreviewed"


class PatternAccessStatusUpdate(BaseModel):
    status: str


class PatternAccessRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: int | None
    name: str
    email: str
    purchase_source: str
    order_number: str
    notes: str | None
    status: str
    created_at: datetime


@router.post(
    "/api/support/pattern-access",
    response_model=PatternAccessRequestOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_pattern_access_request(
    payload: PatternAccessRequestCreate,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    record = PatternAccessRequest(
        customer_id=payload.customer_id or customer.id,
        name=payload.name.strip(),
        email=str(payload.email).strip().lower(),
        purchase_source=payload.purchase_source.strip(),
        order_number=payload.order_number.strip(),
        notes=(payload.notes or "").strip() or None,
        status="unreviewed",
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


@router.get(
    "/api/support/pattern-access/mine",
    response_model=list[PatternAccessRequestOut],
)
async def list_my_pattern_access_requests(
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    filters = [PatternAccessRequest.customer_id == customer.id]
    if customer.email:
        filters.append(
            PatternAccessRequest.email == customer.email.strip().lower()
        )

    stmt = (
        select(PatternAccessRequest)
        .where(or_(*filters))
        .order_by(PatternAccessRequest.created_at.desc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.get(
    "/api/admin/support/pattern-access",
    response_model=list[PatternAccessRequestOut],
)
async def list_all_pattern_access_requests(
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(PatternAccessRequest).order_by(
        PatternAccessRequest.created_at.desc()
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.patch(
    "/api/admin/support/pattern-access/{request_id}",
    response_model=PatternAccessRequestOut,
)
async def update_pattern_access_request_status(
    request_id: uuid.UUID,
    payload: PatternAccessStatusUpdate,
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
):
    normalized = payload.status.strip().lower()
    if normalized not in ALLOWED_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid status. Allowed: {sorted(ALLOWED_STATUSES)}",
        )

    result = await db.execute(
        select(PatternAccessRequest).where(PatternAccessRequest.id == request_id)
    )
    record = result.scalar_one_or_none()
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Request not found.",
        )

    record.status = normalized
    await db.commit()
    await db.refresh(record)
    return record
