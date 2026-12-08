import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timezone

import httpx
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.customer import ShopifyCustomer
from models.pattern import Pattern

router = APIRouter()

IS_PROD = os.environ.get("APP_ENV", "development").lower() == "production"
CALLBACK_URL = (
    os.environ.get("SHOPIFY_CALLBACK_URL")
    or os.environ.get("SHOPIFY_REDIRECT_URI")
    or "https://patterns.ashme5280.com/auth/shopify/callback"
)
DISCOVERY_URL = "https://ashme5280.com/.well-known/openid-configuration"
SESSION_TTL = 60 * 60 * 24 * 7  # 7 days

ADMIN_SHOPIFY_GID = os.environ.get("ADMIN_SHOPIFY_GID", "").strip()
ADMIN_SHOPIFY_EMAIL = os.environ.get("ADMIN_SHOPIFY_EMAIL", "").strip().lower()

# Optional: Shopify Admin GraphQL & Webhook credentials to sync Appstle membership tags
SHOPIFY_SHOP_DOMAIN = os.environ.get("SHOPIFY_SHOP_DOMAIN", "ashme5280.myshopify.com")
SHOPIFY_ADMIN_TOKEN = os.environ.get("SHOPIFY_ADMIN_ACCESS_TOKEN", "")
SHOPIFY_WEBHOOK_SECRET = (
    os.environ.get("SHOPIFY_WEBHOOK_SECRET")
    or os.environ.get("SHOPIFY_CLIENT_SECRET", "")
).strip()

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


def normalize_shopify_customer_gid(raw_id: str | int) -> str:
    """Convert bare numeric Shopify customer IDs to gid://shopify/Customer/<id>."""
    cleaned = str(raw_id).strip()
    if cleaned.startswith("gid://"):
        return cleaned
    return f"gid://shopify/Customer/{cleaned}"


def match_appstle_tag(tags: list[str]) -> tuple[bool, str | None]:
    """Return (is_active_member, matched_tag) from a list of customer tag strings."""
    cleaned_tags = [t.strip() for t in tags if t and t.strip()]
    matched = next((t for t in cleaned_tags if t.lower() in APPSTLE_MEMBER_TAGS), None)
    return (matched is not None), matched


def verify_shopify_webhook_hmac(raw_body: bytes, hmac_header: str | None) -> bool:
    """Verify X-Shopify-Hmac-Sha256 header against the raw request body."""
    if not SHOPIFY_WEBHOOK_SECRET or not hmac_header:
        return False
    digest = hmac.new(
        SHOPIFY_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).digest()
    computed_hmac = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(computed_hmac, hmac_header.strip())


async def sync_customer_redis_sessions(
    customer_gid: str,
    is_active_member: bool,
    membership_tier: str | None,
) -> int:
    """Update cached membership state across any active Redis sessions for this customer."""
    updated_count = 0
    async for key in redis.scan_iter(match="customer_session:*"):
        raw = await redis.get(key)
        if not raw:
            continue
        try:
            session_data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        if session_data.get("customer_sub") == customer_gid:
            ttl = await redis.ttl(key)
            session_data["is_active_member"] = is_active_member
            session_data["membership_tier"] = membership_tier
            if ttl and ttl > 0:
                await redis.setex(key, ttl, json.dumps(session_data))
            else:
                await redis.set(key, json.dumps(session_data))
            updated_count += 1

    return updated_count


async def check_appstle_membership(shopify_customer_gid: str) -> tuple[bool, str | None]:
    """Query Shopify Admin GraphQL API for Appstle-applied customer tags."""
    if not SHOPIFY_ADMIN_TOKEN:
        return False, None

    normalized_gid = normalize_shopify_customer_gid(shopify_customer_gid)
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
            json={"query": query, "variables": {"id": normalized_gid}},
        )
        resp.raise_for_status()
        data = resp.json()

    customer_node = (data.get("data") or {}).get("customer") or {}
    return match_appstle_tag(customer_node.get("tags") or [])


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
    raw_sub = userinfo.get("sub")
    if not raw_sub:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No validated customer identity was returned.",
        )

    customer_gid = normalize_shopify_customer_gid(raw_sub)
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


@router.post("/webhooks/shopify/customers-update")
async def shopify_customers_update_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_shopify_hmac_sha256: str | None = Header(default=None, alias="X-Shopify-Hmac-Sha256"),
    x_shopify_topic: str | None = Header(default=None, alias="X-Shopify-Topic"),
):
    """Receive Shopify customers/update webhooks and sync Appstle membership tags immediately."""
    raw_body = await request.body()
    if not verify_shopify_webhook_hmac(raw_body, x_shopify_hmac_sha256):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Shopify webhook HMAC signature.",
        )

    if x_shopify_topic and x_shopify_topic != "customers/update":
        return {"ok": True, "ignored_topic": x_shopify_topic}

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed JSON payload.",
        )

    raw_id = payload.get("admin_graphql_api_id") or payload.get("id")
    if not raw_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing customer identifier in webhook payload.",
        )

    customer_gid = normalize_shopify_customer_gid(raw_id)

    # Shopify REST webhook payloads send `tags` as a comma-separated string (or list)
    raw_tags = payload.get("tags") or ""
    if isinstance(raw_tags, str):
        tag_list = [t.strip() for t in raw_tags.split(",") if t.strip()]
    elif isinstance(raw_tags, list):
        tag_list = [str(t).strip() for t in raw_tags if str(t).strip()]
    else:
        tag_list = []

    is_member, tier_tag = match_appstle_tag(tag_list)
    now = datetime.now(timezone.utc)

    first_name = (payload.get("first_name") or "").strip()
    last_name = (payload.get("last_name") or "").strip()
    full_name = f"{first_name} {last_name}".strip() or None
    email = (payload.get("email") or "").strip() or None

    stmt = select(ShopifyCustomer).where(
        ShopifyCustomer.shopify_customer_gid == customer_gid
    )
    result = await db.execute(stmt)
    customer = result.scalar_one_or_none()

    if customer is None:
        # Pre-seed the customer record so membership is active on first login
        customer = ShopifyCustomer(
            shopify_customer_gid=customer_gid,
            email=email,
            display_name=full_name or email,
            is_active_member=is_member,
            membership_tier=tier_tag,
            membership_checked_at=now,
            last_login_at=now,
        )
        db.add(customer)
    else:
        if email:
            customer.email = email
        if full_name:
            customer.display_name = full_name
        customer.is_active_member = is_member
        customer.membership_tier = tier_tag
        customer.membership_checked_at = now

    await db.commit()
    sessions_updated = await sync_customer_redis_sessions(
        customer_gid=customer_gid,
        is_active_member=is_member,
        membership_tier=tier_tag,
    )

    return {
        "ok": True,
        "customer_gid": customer_gid,
        "is_active_member": is_member,
        "membership_tier": tier_tag,
        "sessions_updated": sessions_updated,
    }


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
    if ADMIN_SHOPIFY_GID and normalize_shopify_customer_gid(
        customer.shopify_customer_gid
    ) == normalize_shopify_customer_gid(ADMIN_SHOPIFY_GID):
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
