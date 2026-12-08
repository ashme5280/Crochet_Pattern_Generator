import json
import os
import secrets
from datetime import datetime, timezone

import httpx
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.customer import ShopifyCustomer
from models.pattern import Pattern

router = APIRouter()

IS_PROD = os.environ.get("APP_ENV", "development").lower() == "production"
CALLBACK_URL = os.environ.get(
    "SHOPIFY_CALLBACK_URL",
    "https://patterns.ashme5280.com/auth/shopify/callback",
)
DISCOVERY_URL = "https://ashme5280.com/.well-known/openid-configuration"
SESSION_TTL = 60 * 60 * 24 * 7  # 7 days

ADMIN_SHOPIFY_GID = os.environ.get("ADMIN_SHOPIFY_GID", "").strip()
ADMIN_SHOPIFY_EMAIL = os.environ.get("ADMIN_SHOPIFY_EMAIL", "").strip().lower()

# Optional: Shopify Admin GraphQL credentials to check Appstle membership tags
SHOPIFY_SHOP_DOMAIN = os.environ.get("SHOPIFY_SHOP_DOMAIN", "ashme5280.myshopify.com")
SHOPIFY_ADMIN_TOKEN = os.environ.get("SHOPIFY_ADMIN_ACCESS_TOKEN", "")
APPSTLE_MEMBER_TAGS = {
    t.strip().lower()
    for t in os.environ.get("APPSTLE_MEMBER_TAGS", "appstle_member").split(",")
    if t.strip()
}

redis = Redis.from_url(
    os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
    decode_responses=True,
)

oauth = OAuth()
oauth.register(
    name="shopify",
    client_id=os.environ["SHOPIFY_CLIENT_ID"],
    client_secret=os.environ["SHOPIFY_CLIENT_SECRET"],
    server_metadata_url=DISCOVERY_URL,
    client_kwargs={
        "scope": "openid email customer-account-api:full",
        "token_endpoint_auth_method": "client_secret_basic",
    },
)


async def check_appstle_membership(shopify_customer_gid: str) -> tuple[bool, str | None]:
    """Query Shopify Admin GraphQL API for Appstle-applied customer tags."""
    if not SHOPIFY_ADMIN_TOKEN:
        return False, None

    url = f"https://{SHOPIFY_SHOP_DOMAIN}/admin/api/2025-10/graphql.json"
    query = """
    query($id: ID!) {
      customer(id: $id) {
        id
        tags
      }
    }
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            url,
            headers={
                "X-Shopify-Access-Token": SHOPIFY_ADMIN_TOKEN,
                "Content-Type": "application/json",
            },
            json={"query": query, "variables": {"id": shopify_customer_gid}},
        )
        resp.raise_for_status()
        data = resp.json()

    customer_node = (data.get("data") or {}).get("customer") or {}
    tags = [t.strip() for t in (customer_node.get("tags") or [])]
    matched = next((t for t in tags if t.lower() in APPSTLE_MEMBER_TAGS), None)
    return (matched is not None), matched


@router.get("/auth/shopify/login")
async def shopify_login(request: Request):
    return await oauth.shopify.authorize_redirect(
        request,
        CALLBACK_URL,
        nonce=secrets.token_urlsafe(32),
    )


@router.get("/auth/shopify/callback")
async def shopify_callback(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    try:
        token = await oauth.shopify.authorize_access_token(request)
    except OAuthError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Login failed. Please start sign-in again.",
        )

    userinfo = token.get("userinfo") or {}
    customer_gid = userinfo.get("sub")
    if not customer_gid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No validated customer identity was returned.",
        )

    is_member, tier_tag = await check_appstle_membership(customer_gid)
    now = datetime.now(timezone.utc)

    stmt = select(ShopifyCustomer).where(
        ShopifyCustomer.shopify_customer_gid == customer_gid
    )
    result = await db.execute(stmt)
    customer = result.scalar_one_or_none()

    if customer is None:
        customer = ShopifyCustomer(
            shopify_customer_gid=customer_gid,
            email=userinfo.get("email"),
            display_name=userinfo.get("name") or userinfo.get("email"),
            is_active_member=is_member,
            membership_tier=tier_tag,
            membership_checked_at=now,
            last_login_at=now,
        )
        db.add(customer)
    else:
        if userinfo.get("email"):
            customer.email = userinfo["email"]
        if userinfo.get("name"):
            customer.display_name = userinfo["name"]
        customer.is_active_member = is_member
        customer.membership_tier = tier_tag
        customer.membership_checked_at = now
        customer.last_login_at = now

    await db.commit()
    await db.refresh(customer)

    old_sid = request.session.get("sid")
    if old_sid:
        await redis.delete(f"customer_session:{old_sid}")

    session_id = secrets.token_urlsafe(32)
    await redis.setex(
        f"customer_session:{session_id}",
        SESSION_TTL,
        json.dumps({
            "customer_db_id": customer.id,
            "customer_sub": customer_gid,
            "is_active_member": customer.is_active_member,
            "membership_tier": customer.membership_tier,
            "token": dict(token),
        }),
    )

    request.session.clear()
    request.session["sid"] = session_id

    return RedirectResponse("/", status_code=303)


@router.post("/auth/logout")
@router.get("/auth/logout")
async def logout(request: Request):
    sid = request.session.get("sid")
    if sid:
        await redis.delete(f"customer_session:{sid}")
    request.session.clear()
    return RedirectResponse("/", status_code=303)


async def get_current_customer(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ShopifyCustomer:
    sid = request.session.get("sid")
    if not sid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")

    stored = await redis.get(f"customer_session:{sid}")
    if not stored:
        request.session.clear()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    # Sliding TTL refresh on active usage
    await redis.expire(f"customer_session:{sid}", SESSION_TTL)

    session_data = json.loads(stored)
    customer = await db.get(ShopifyCustomer, session_data["customer_db_id"])
    if not customer:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Customer not found")

    return customer


async def get_optional_customer(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ShopifyCustomer | None:
    sid = request.session.get("sid")
    if not sid:
        return None
    stored = await redis.get(f"customer_session:{sid}")
    if not stored:
        request.session.clear()
        return None
    await redis.expire(f"customer_session:{sid}", SESSION_TTL)
    session_data = json.loads(stored)
    return await db.get(ShopifyCustomer, session_data["customer_db_id"])


def is_admin_customer(customer: ShopifyCustomer | None) -> bool:
    if customer is None:
        return False
    if ADMIN_SHOPIFY_GID and customer.shopify_customer_gid == ADMIN_SHOPIFY_GID:
        return True
    if ADMIN_SHOPIFY_EMAIL and customer.email and customer.email.lower() == ADMIN_SHOPIFY_EMAIL:
        return True
    return False


async def require_admin(
    customer: ShopifyCustomer = Depends(get_current_customer),
) -> ShopifyCustomer:
    if not is_admin_customer(customer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the site admin can upload or manage catalog patterns.",
        )
    return customer


def can_access_pattern(customer: ShopifyCustomer, pattern: Pattern) -> bool:
    if is_admin_customer(customer):
        return True
    if not pattern.is_published or not customer.is_active_member:
        return False
    if pattern.required_tier and customer.membership_tier != pattern.required_tier:
        return False
    return True


async def require_active_member(
    customer: ShopifyCustomer = Depends(get_current_customer),
) -> ShopifyCustomer:
    if not customer.is_active_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active ashme5280 membership required.",
        )
    return customer
