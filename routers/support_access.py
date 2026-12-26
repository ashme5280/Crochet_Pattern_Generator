import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.customer import ShopifyCustomer
from routers.proxy_guards import require_direct_admin
from routers.shopify_auth import get_current_customer

router = APIRouter(tags=["support-access"])


class PatternAccessRequestCreate(BaseModel):
    name: str
    email: EmailStr
    purchase_source: str
    order_number: str
    notes: str | None = None
    customer_id: int | None = None
    status: str = "unreviewed"


class PatternAccessStatusUpdate(BaseModel):
    status: str


@router.post("/api/support/pattern-access", status_code=status.HTTP_201_CREATED)
async def create_pattern_access_request(
    payload: PatternAccessRequestCreate,
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    # Persist with customer_id = payload.customer_id or customer.id and status = "unreviewed"
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Wire to DB model")


@router.get("/api/support/pattern-access/mine")
async def list_my_pattern_access_requests(
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    # Return requests matching customer.id or customer.email
    return []


@router.get("/api/admin/support/pattern-access")
async def list_all_pattern_access_requests(
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
):
    # Return all requests ordered by created_at desc
    return []


@router.patch("/api/admin/support/pattern-access/{request_id}")
async def update_pattern_access_request_status(
    request_id: str,
    payload: PatternAccessStatusUpdate,
    admin_customer: ShopifyCustomer = Depends(require_direct_admin),
    db: AsyncSession = Depends(get_db),
):
    # Validate status in {"unreviewed", "processed_confirmed", "processed_rejected"} and update DB
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Wire to DB model")
