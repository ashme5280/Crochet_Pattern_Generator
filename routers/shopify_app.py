import json
import logging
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

logger = logging.getLogger(__name__)
router = APIRouter()

IS_PROD = os.environ.get("APP_ENV", "development").lower() == "production"
CALLBACK_URL = os.environ.get(
    "SHOPIFY_CALLBACK_URL",
    os.environ.get(
        "SHOPIFY_REDIRECT_URI",
        "https://patterns.ashme5280.com/auth/shopify/callback",
    ),
)
_AUTH_ISSUER = os.environ.get("SHOPIFY_AUTH_ISSUER", "").strip().rstrip("/")
DISCOVERY_URL = os.environ.get(
    "SHOPIFY_DISCOVERY_URL",
    f"{_AUTH_ISSUER}/.well-known/openid-configuration"
    if _AUTH_ISSUER
    else "https://ashme5280.com/.well-known/openid-configuration",
)
SESSION_TTL = 60 * 60 * 24 * 7  # 7 days

ADMIN_SHOPIFY_GID = os.environ.get("ADMIN_SHOPIFY_GID", "").strip()
ADMIN_SHOPIFY_EMAIL = os.environ.get("ADMIN_SHOPIFY_EMAIL", "").strip().lower()

# Optional: Shopify Admin GraphQL credentials to check Appstle membership tags
SHOPIFY_SHOP_DOMAIN = os.environ.get(
    "SHOPIFY_STORE_DOMAIN",
    os.environ.get("SHOPIFY_SHOP_DOMAIN", "ashme5280.myshopify.com"),
).strip()
SHOPIFY_ADMIN_TOKEN = os.environ.get("SHOPIFY_ADMIN_ACCESS_TOKEN", "").strip()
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


async def close_redis() -> None:
    await redis.aclose()


async def check_appstle_membership(
    shopify_customer_gid: str,
    *,
    fallback_active: bool = False,
    fallback_tier: str | None = None,
    fallback_tags: list[str] | None = None,
) -> tuple[bool, str | None, list[str]]:
    """Query Shopify Admin GraphQL API for Appstle and SKU customer tags."""
    if not SHOPIFY_ADMIN_TOKEN:
        return fallback_active, fallback_tier, (fallback_tags or [])

    url = f"https://{SHOPIFY_SHOP_DOMAIN}/admin/api/2025-10/graphql.json"
    query = """
    query($id: ID!) {
      customer(id: $id) {
        id
        tags
      }
    }
    """
    try:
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
            payload = resp.json()
    except httpx.HTTPError as exc:
        logger.warning("Shopify tag lookup failed for %s: %s", shopify_customer_gid, exc)
        return fallback_active, fallback_tier, (fallback_tags or [])

    if payload.get("errors"):
        logger.warning("Shopify GraphQL errors for %s: %s", shopify_customer_gid, payload["errors"])
        return fallback_active, fallback_tier, (fallback_tags or [])

    customer_node = (payload.get("data") or {}).get("customer") or {}
    tags = [t.strip().lower() for t in (customer_node.get("tags") or []) if t.strip()]
    matched = next((t for t in tags if t in APPSTLE_MEMBER_TAGS), None)
    return (matched is not None), matched, tags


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

    now = datetime.now(timezone.utc)
    stmt = select(ShopifyCustomer).where(
        ShopifyCustomer.shopify_customer_gid == customer_gid
    )
    result = await db.execute(stmt)
    customer = result.scalar_one_or_none()

    is_member, tier_tag, all_tags = await check_appstle_membership(
        customer_gid,
        fallback_active=customer.is_active_member if customer else False,
        fallback_tier=customer.membership_tier if customer else None,
        fallback_tags=[],
    )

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
            "tags": all_tags,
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


async def _load_session_customer(
    request: Request,
    db: AsyncSession,
) -> ShopifyCustomer | None:
    sid = request.session.get("sid")
    if not sid:
        return None

    key = f"customer_session:{sid}"
    stored = await redis.get(key)
    if not stored:
        request.session.clear()
        return None

    await redis.expire(key, SESSION_TTL)
    session_data = json.loads(stored)
    customer_db_id = session_data.get("customer_db_id")
    if not customer_db_id:
        return None

    customer = await db.get(ShopifyCustomer, customer_db_id)
    if customer is not None:
        customer.shopify_tags = set(session_data.get("tags") or [])
    return customer


async def get_current_customer(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ShopifyCustomer:
    sid = request.session.get("sid")
    if not sid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")

    customer = await _load_session_customer(request, db)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    return customer


async def get_optional_customer(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ShopifyCustomer | None:
    return await _load_session_customer(request, db)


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
    if not pattern.is_published:
        return False

    customer_tags = getattr(customer, "shopify_tags", set()) or set()
    if customer.membership_tier:
        customer_tags = customer_tags | {customer.membership_tier.strip().lower()}

    # Blank required_tier = free pattern (accessible to everyone signed in)
    if not pattern.required_tier or not pattern.required_tier.strip():
        return True

    required_tag = pattern.required_tier.strip().lower()

    # Paid SKU patterns: allow anyone who owns the exact tag (free or member)
    if required_tag.startswith("sku-"):
        return required_tag in customer_tags

    # Member-exclusive patterns (e.g., the-knotty-club): active member AND has the tag
    return customer.is_active_member and (required_tag in customer_tags)


async def require_active_member(
    customer: ShopifyCustomer = Depends(get_current_customer),
) -> ShopifyCustomer:
    if not customer.is_active_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active ashme5280 membership required.",
        )
    return customer
