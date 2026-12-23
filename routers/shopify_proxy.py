from fastapi import APIRouter, HTTPException, Request, status
from routers.proxy_guards import verify_shopify_proxy_hmac

router = APIRouter(prefix="/proxy/yarn", tags=["shopify-proxy"])


@router.get("/{subpath:path}")
async def handle_proxy_subpath(subpath: str, request: Request):
    if not verify_shopify_proxy_hmac(request):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Shopify App Proxy signature.",
        )

    if subpath.startswith("patterns"):
        return {"route": "patterns", "subpath": subpath}
    if subpath.startswith("gallery"):
        return {"route": "gallery", "subpath": subpath}

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown proxy route.")
