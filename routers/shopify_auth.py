import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from datetime import datetime, timezone

import httpx
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request, status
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
CALLBACK_URL = (
    os.environ.get("SHOPIFY_CALLBACK_URL")
    or os.environ.get("SHOPIFY_REDIRECT_URI")
    or "https://patterns.ashme5280.com/auth/shopify/callback"
)
SHOPIFY_AUTH_ISSUER = (os.environ.get("SHOPIFY_AUTH_ISSUER") or "").strip().rstrip("/")
DISCOVERY_URL = (
    os.environ.get("SHOPIFY_DISCOVERY_URL")
    or (f"{SHOPIFY_AUTH_ISSUER}/.well-known/openid-configuration" if SHOPIFY_AUTH_ISSUER else "")
    or "https://ashme5280.com/.well-known/openid-configuration"
)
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
MEMBER_TIER_TAGS = {"the-knotty-club"}

VALID_VIEW_AS = ("admin", "member", "free")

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
        "token_endpoint_auth_method": os.environ.get(
            "SHOPIFY_TOKEN_AUTH_METHOD", "client_secret_basic"
        ),
    },
)


def normalize_shopify_customer_gid(raw_id: str | int) -> str:
    """Convert bare numeric Shopify customer IDs to gid://shopify/Customer/<id>."""
    cleaned = str(raw_id).strip()
    if cleaned.startswith("gid://"):
        return cleaned
    return f"gid://shopify/Customer/{cleaned}"


def normalize_tags(tags: list[str]) -> list[str]:
    """Return a sorted, deduplicated list of lowercase non-empty tag strings."""
    return sorted({str(t).strip().lower() for t in tags if t and str(t).strip()})


def match_appstle_tag(tags: list[str]) -> tuple[bool, str | None]:
    """Return (is_active_member, matched_tag) from a list of customer tag strings."""
    cleaned_tags = [t.strip() for t in tags if t and t.strip()]
    matched = next((t for t in cleaned_tags if t.lower() in APPSTLE_MEMBER_TAGS), None)
    return (matched is not None), matched


def normalize_view_as(raw: str | None) -> str:
    cleaned = (raw or "admin").strip().lower()
    return cleaned if cleaned in VALID_VIEW_AS else "admin"


def sanitize_redirect_target(target: str | None) -> str:
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return "/"


def verify_shopify_webhook_hmac(raw_body: bytes, hmac_header: str | None) -> bool:
    """Verify X-Shopify-Hmac-Sha256 header against the raw request body."""
    if not hmac_header or not SHOPIFY_WEBHOOK_SECRET:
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
    tags: list[str] | None = None,
) -> int:
    """Update cached membership state and tags across any active Redis sessions for this customer."""
    updated_count = 0
    normalized = normalize_tags(tags or []) if tags is not None else None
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
            if normalized is not None:
                session_data["tags"] = normalized
            if ttl and ttl > 0:
                await redis.setex(key, ttl, json.dumps(session_data))
            else:
                await redis.set(key, json.dumps(session_data))
            updated_count += 1

    return updated_count


_TOKEN_CACHE: dict[str, float | str | None] = {
    "access_token": None,
    "expires_at": 0.0,
}


def get_shopify_store_domain() -> str:
    return (
        os.environ.get("SHOPIFY_STORE_DOMAIN")
        or os.environ.get("SHOPIFY_SHOP_DOMAIN")
        or "ashme5280.myshopify.com"
    ).strip()


async def get_shopify_admin_token(force_refresh: bool = False) -> str:
    now = time.monotonic()
    cached_token = _TOKEN_CACHE.get("access_token")
    expires_at = float(_TOKEN_CACHE.get("expires_at") or 0.0)

    if not force_refresh and cached_token and now < expires_at - 300:
        return str(cached_token)

    store_domain = get_shopify_store_domain()
    admin_client_id = (os.environ.get("SHOPIFY_ADMIN_CLIENT_ID") or "").strip()
    admin_client_secret = (os.environ.get("SHOPIFY_ADMIN_CLIENT_SECRET") or "").strip()

    if admin_client_id and admin_client_secret:
        token_url = f"https://{store_domain}/admin/oauth/access_token"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                token_url,
                data={
                    "client_id": admin_client_id,
                    "client_secret": admin_client_secret,
                    "grant_type": "client_credentials",
                },
            )
            if not resp.is_success:
                raise RuntimeError(
                    f"Admin token exchange failed ({resp.status_code}): {resp.text}"
                )
            payload = resp.json()

        access_token = payload["access_token"]
        expires_in = float(payload.get("expires_in") or 86399)
        _TOKEN_CACHE["access_token"] = access_token
        _TOKEN_CACHE["expires_at"] = now + expires_in
        return access_token

    static_token = (os.environ.get("SHOPIFY_ADMIN_ACCESS_TOKEN") or "").strip()
    if static_token:
        return static_token

    raise RuntimeError(
        "Missing SHOPIFY_ADMIN_CLIENT_ID / SHOPIFY_ADMIN_CLIENT_SECRET (or SHOPIFY_ADMIN_ACCESS_TOKEN)"
    )


async def check_appstle_membership(
    shopify_customer_gid: str,
    *,
    _retried: bool = False,
) -> tuple[bool, str | None, list[str]]:
    """Query Shopify Admin GraphQL API for Appstle membership and normalized customer tags."""
    admin_token = await get_shopify_admin_token(force_refresh=_retried)
    normalized_gid = normalize_shopify_customer_gid(shopify_customer_gid)
    url = f"https://{get_shopify_store_domain()}/admin/api/2025-10/graphql.json"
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
                "X-Shopify-Access-Token": admin_token,
                "Content-Type": "application/json",
            },
            json={"query": query, "variables": {"id": normalized_gid}},
        )
        if resp.status_code == 401 and not _retried:
            _TOKEN_CACHE["access_token"] = None
            _TOKEN_CACHE["expires_at"] = 0.0
            return await check_appstle_membership(shopify_customer_gid, _retried=True)
        resp.raise_for_status()
        data = resp.json()

    customer_node = (data.get("data") or {}).get("customer") or {}
    raw_tags = [str(t) for t in (customer_node.get("tags") or []) if t is not None]
    is_member, tier_tag = match_appstle_tag(raw_tags)
    return is_member, tier_tag, normalize_tags(raw_tags)


@router.get("/auth/shopify/login")
async def shopify_login(request: Request, next: str = "/"):
    request.session["post_login_redirect"] = sanitize_redirect_target(next)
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
    except OAuthError as exc:
        logger.warning("Shopify OAuth callback failed: %s", exc)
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
    now = datetime.now(timezone.utc)

    stmt = select(ShopifyCustomer).where(
        ShopifyCustomer.shopify_customer_gid == customer_gid
    )
    result = await db.execute(stmt)
    customer = result.scalar_one_or_none()

    existing_session_tags: list[str] = []
    old_sid = request.session.get("sid")
    if old_sid:
        old_raw = await redis.get(f"customer_session:{old_sid}")
        if old_raw:
            try:
                old_data = json.loads(old_raw)
                if isinstance(old_data, dict):
                    existing_session_tags = normalize_tags(old_data.get("tags") or [])
            except json.JSONDecodeError:
                pass

    try:
        is_member, tier_tag, customer_tags = await check_appstle_membership(customer_gid)
        membership_checked_at = now
    except Exception:
        logger.exception("Failed to sync Appstle membership for %s", customer_gid)
        is_member = customer.is_active_member if customer is not None else False
        tier_tag = customer.membership_tier if customer is not None else None
        membership_checked_at = (
            customer.membership_checked_at if customer is not None else None
        )
        customer_tags = existing_session_tags
        if tier_tag:
            customer_tags = normalize_tags(customer_tags + [tier_tag])

    if customer is None:
        customer = ShopifyCustomer(
            shopify_customer_gid=customer_gid,
            email=userinfo.get("email"),
            display_name=userinfo.get("name") or userinfo.get("email"),
            is_active_member=is_member,
            membership_tier=tier_tag,
            membership_checked_at=membership_checked_at,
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
        customer.membership_checked_at = membership_checked_at
        customer.last_login_at = now

    await db.commit()
    await db.refresh(customer)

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
            "tags": customer_tags,
            "view_as": "admin",
            "token": dict(token),
        }),
    )

    redirect_target = sanitize_redirect_target(
        request.session.pop("post_login_redirect", "/")
    )
    request.session.clear()
    request.session["sid"] = session_id

    return RedirectResponse(redirect_target, status_code=303)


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

    raw_tags = payload.get("tags") or ""
    if isinstance(raw_tags, str):
        tag_list = [t.strip() for t in raw_tags.split(",") if t.strip()]
    elif isinstance(raw_tags, list):
        tag_list = [str(t).strip() for t in raw_tags if str(t).strip()]
    else:
        tag_list = []

    normalized_tags = normalize_tags(tag_list)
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
        tags=normalized_tags,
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


async def _load_session_payload(request: Request) -> dict | None:
    sid = request.session.get("sid")
    if not sid:
        return None
    stored = await redis.get(f"customer_session:{sid}")
    if not stored:
        request.session.clear()
        return None
    try:
        data = json.loads(stored)
    except json.JSONDecodeError:
        request.session.clear()
        return None
    if not isinstance(data, dict) or "customer_db_id" not in data:
        return None
    await redis.expire(f"customer_session:{sid}", SESSION_TTL)
    return data


async def get_current_customer(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ShopifyCustomer:
    session_data = await _load_session_payload(request)
    if not session_data:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")

    customer = await db.get(ShopifyCustomer, session_data["customer_db_id"])
    if not customer:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Customer not found")

    customer.shopify_tags = set(normalize_tags(session_data.get("tags") or []))
    return customer


async def get_optional_customer(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ShopifyCustomer | None:
    session_data = await _load_session_payload(request)
    if not session_data:
        return None
    customer = await db.get(ShopifyCustomer, session_data["customer_db_id"])
    if customer is not None:
        customer.shopify_tags = set(normalize_tags(session_data.get("tags") or []))
    return customer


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


async def get_view_context(
    request: Request,
    customer: ShopifyCustomer | None,
) -> dict[str, object]:
    """Return UI preview flags without altering real authorization checks."""
    actual_is_admin = is_admin_customer(customer)
    view_as = "admin"
    if actual_is_admin:
        session_data = await _load_session_payload(request)
        if session_data:
            view_as = normalize_view_as(session_data.get("view_as"))

    effective_is_admin = actual_is_admin and view_as == "admin"
    if effective_is_admin:
        effective_is_member = True
    elif view_as == "member":
        effective_is_member = True
    elif view_as == "free":
        effective_is_member = False
    else:
        effective_is_member = bool(customer and customer.is_active_member)

    return {
        "actual_is_admin": actual_is_admin,
        "view_as": view_as,
        "effective_is_admin": effective_is_admin,
        "effective_is_member": effective_is_member,
    }


@router.post("/api/admin/view-as")
async def set_admin_view_as(
    request: Request,
    view_as: str = Form(...),
    redirect_to: str = Form("/"),
    customer: ShopifyCustomer = Depends(get_current_customer),
):
    from routers.proxy_guards import _is_shopify_app_proxy_request

    if _is_shopify_app_proxy_request(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin endpoints cannot be accessed via Shopify App Proxy.",
        )

    if not is_admin_customer(customer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the site admin can switch preview tiers.",
        )

    sid = request.session.get("sid")
    if not sid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No active session")

    key = f"customer_session:{sid}"
    raw = await redis.get(key)
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid session data")

    payload["view_as"] = normalize_view_as(view_as)
    ttl = await redis.ttl(key)
    if ttl and ttl > 0:
        await redis.setex(key, ttl, json.dumps(payload))
    else:
        await redis.set(key, json.dumps(payload))

    return RedirectResponse(sanitize_redirect_target(redirect_to), status_code=303)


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

    customer_tags = set(normalize_tags(list(getattr(customer, "shopify_tags", set()) or set())))
    if customer.membership_tier:
        customer_tags.add(customer.membership_tier.strip().lower())

    required_tag = (pattern.required_tier or "").strip().lower()

    # Blank = free pattern for all signed-in users
    if not required_tag:
        return True

    # SKU-gated = must be explicitly purchased (present in customer's Shopify tags)
    if required_tag.startswith("sku-"):
        return required_tag in customer_tags

    # Membership-tier gated (e.g., the-knotty-club or Appstle member tags)
    is_member = (
        bool(customer.is_active_member)
        or bool(customer_tags & APPSTLE_MEMBER_TAGS)
        or bool(customer_tags & MEMBER_TIER_TAGS)
    )
    if required_tag in MEMBER_TIER_TAGS or required_tag in APPSTLE_MEMBER_TAGS:
        return is_member

    return is_member and (required_tag in customer_tags)


async def require_active_member(
    customer: ShopifyCustomer = Depends(get_current_customer),
) -> ShopifyCustomer:
    if not customer.is_active_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active ashme5280 membership required.",
        )
    return customer


@router.post("/api/admin/refresh-tags")
async def refresh_admin_tags(
    request: Request,
    redirect_to: str = Form("/"),
    customer: ShopifyCustomer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    from routers.proxy_guards import _is_shopify_app_proxy_request

    if _is_shopify_app_proxy_request(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin endpoints cannot be accessed via Shopify App Proxy.",
        )

    if not is_admin_customer(customer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the site admin can force-refresh tags.",
        )

    now = datetime.now(timezone.utc)
    try:
        is_member, tier_tag, customer_tags = await check_appstle_membership(
            customer.shopify_customer_gid
        )
    except Exception as exc:
        logger.exception("Manual tag refresh failed for %s", customer.shopify_customer_gid)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to fetch tags from Shopify Admin API: {exc}",
        )

    customer.is_active_member = is_member
    customer.membership_tier = tier_tag
    customer.membership_checked_at = now
    await db.commit()
    await db.refresh(customer)

    sessions_updated = await sync_customer_redis_sessions(
        customer_gid=customer.shopify_customer_gid,
        is_active_member=is_member,
        membership_tier=tier_tag,
        tags=customer_tags,
    )

    # If called from a browser form (HTML/form), redirect back; if called via fetch/curl JSON, return details
    accept = (request.headers.get("accept") or "").lower()
    if "application/json" in accept and request.headers.get("content-type", "").startswith("application/json"):
        return {
            "ok": True,
            "customer_gid": customer.shopify_customer_gid,
            "is_active_member": is_member,
            "membership_tier": tier_tag,
            "tags": customer_tags,
            "sessions_updated": sessions_updated,
        }

    return RedirectResponse(sanitize_redirect_target(redirect_to), status_code=303)
