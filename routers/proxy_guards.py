import hashlib
import hmac
import os
from fastapi import Depends, HTTPException, Request, status

from routers.shopify_auth import ShopifyCustomer, require_admin


def _is_shopify_app_proxy_request(request: Request) -> bool:
    qp = request.query_params
    has_proxy_params = {"shop", "path_prefix", "signature"}.issubset(qp.keys())
    forwarded_host = (request.headers.get("x-forwarded-host") or "").lower()
    is_storefront_proxy = forwarded_host.endswith(".myshopify.com") or "ashme5280.com" in forwarded_host
    return has_proxy_params or (is_storefront_proxy and "timestamp" in qp)


def verify_shopify_proxy_hmac(request: Request) -> bool:
    """Verify Shopify App Proxy HMAC (sorts keys, joins multi-values with commas)."""
    secret = os.environ.get("SHOPIFY_API_SECRET", "").encode()
    signature = request.query_params.get("signature", "")
    if not secret or not signature:
        return False

    grouped: dict[str, list[str]] = {}
    for k, v in request.query_params.multi_items():
        if k == "signature":
            continue
        grouped.setdefault(k, []).append(v)

    message = "".join(f"{k}={','.join(grouped[k])}" for k in sorted(grouped)).encode()
    digest = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, signature)


async def require_direct_admin(
    request: Request,
    admin_customer: ShopifyCustomer = Depends(require_admin),
) -> ShopifyCustomer:
    """Block admin endpoints if the request arrived via a Shopify App Proxy."""
    if _is_shopify_app_proxy_request(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin endpoints cannot be accessed via Shopify App Proxy.",
        )
    return admin_customer
