import hashlib
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from handoff import sign_handoff_token
from routers.shopify_auth import get_current_customer

router = APIRouter(prefix="/apps/yarn/api", tags=["yarn-proxy"])
PaletteScope = Literal["all", "mine"]


@dataclass(frozen=True)
class _ProxySettings:
    HANDOFF_SECRET: str
    YARN_API_BASE_URL: str


def _load_settings() -> _ProxySettings:
    secret = (
        os.environ.get("HANDOFF_SECRET")
        or os.environ.get("PALETTE_HANDOFF_SECRET")
        or ""
    ).strip()
    base_url = (
        os.environ.get("YARN_API_BASE_URL")
        or "http://127.0.0.1:8001"
    ).strip().rstrip("/")
    return _ProxySettings(HANDOFF_SECRET=secret, YARN_API_BASE_URL=base_url)


async def get_yarn_api_client() -> AsyncIterator[httpx.AsyncClient]:
    cfg = _load_settings()
    async with httpx.AsyncClient(
        base_url=cfg.YARN_API_BASE_URL,
        timeout=10.0,
    ) as client:
        yield client


class YarnSwatchDTO(BaseModel):
    id: str | int | None = None
    brand: str | None = None
    line: str | None = None
    colorway: str | None = None
    name: str | None = None
    weight: str | None = None
    hex: str = "#e5e7eb"
    skein_yards: int | float | None = None
    skein_grams: int | float | None = None


class SavedPaletteDTO(BaseModel):
    id: str | int
    name: str = "Untitled Palette"
    is_pinned: bool = False
    is_mine: bool = False
    swatches: list[YarnSwatchDTO] = Field(default_factory=list)


class SavedPalettesResponse(BaseModel):
    items: list[SavedPaletteDTO] = Field(default_factory=list)


def _normalize_palette_item(raw: dict[str, Any]) -> SavedPaletteDTO:
    raw_swatches = raw.get("swatches") or raw.get("items") or raw.get("colors") or []
    swatches = [
        YarnSwatchDTO(
            id=s.get("id") or s.get("colorway_id") or s.get("yarn_id"),
            brand=s.get("brand"),
            line=s.get("product_name") or s.get("line"),
            colorway=s.get("brand_color_name") or s.get("colorway") or s.get("name"),
            name=s.get("brand_color_name") or s.get("name"),
            weight=s.get("weight"),
            hex=s.get("hex_color") or s.get("hex") or s.get("bg") or "#e5e7eb",
            skein_yards=s.get("skein_yards"),
            skein_grams=s.get("skein_grams"),
        )
        for s in raw_swatches
        if isinstance(s, dict)
    ]
    return SavedPaletteDTO(
        id=raw.get("id") or raw.get("palette_id") or "",
        name=raw.get("name") or raw.get("title") or "Untitled Palette",
        is_pinned=bool(raw.get("is_pinned", raw.get("pinned", False))),
        is_mine=bool(raw.get("is_mine", False)),
        swatches=swatches,
    )


def _extract_upstream_detail(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict) and data.get("detail"):
            return str(data["detail"])
    except ValueError:
        pass
    text = (resp.text or "").strip()
    if text.startswith("<"):
        return f"Upstream YarnAPI error ({resp.status_code})"
    return text or "Upstream error"


@router.get("/palettes/saved")
async def get_saved_yarn_palettes(
    request: Request,
    scope: PaletteScope = Query(default="all"),
    pinned: bool = Query(default=False),
    q: str | None = Query(default=None, max_length=120),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    customer=Depends(get_current_customer),
    http_client: httpx.AsyncClient = Depends(get_yarn_api_client),
) -> Response:
    cfg = _load_settings()
    if not cfg.HANDOFF_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="HANDOFF_SECRET is not configured",
        )

    service_token = sign_handoff_token(
        payload={"sub": str(customer.id), "email": customer.email},
        secret=cfg.HANDOFF_SECRET,
        ttl_seconds=60,
        audience="yarn_api",
        scope="palettes_read",
    )

    params: dict[str, Any] = {
        "customer_id": str(customer.id),
        "scope": scope,
    }
    if pinned:
        params["pinned"] = "true"
    if q:
        params["q"] = q.strip()

    headers: dict[str, str] = {"X-Handoff-Token": service_token}
    incoming_inm = if_none_match or request.headers.get("if-none-match")
    if incoming_inm:
        headers["If-None-Match"] = incoming_inm

    try:
        resp = await http_client.get(
            "/api/palettes/saved",
            params=params,
            headers=headers,
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach YarnAPI palettes service",
        ) from exc

    if resp.status_code == status.HTTP_304_NOT_MODIFIED:
        out_headers: dict[str, str] = {
            "Vary": "X-Handoff-Token, Accept-Encoding",
        }
        if etag := resp.headers.get("etag"):
            out_headers["ETag"] = etag
        if cc := resp.headers.get("cache-control"):
            out_headers["Cache-Control"] = cc
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=out_headers)

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=resp.status_code,
            detail=_extract_upstream_detail(resp),
        )

    payload = resp.json()
    raw_items = (
        payload
        if isinstance(payload, list)
        else (payload.get("items") or payload.get("palettes") or [])
    )
    items = [_normalize_palette_item(item) for item in raw_items if isinstance(item, dict)]

    if pinned:
        items = [item for item in items if item.is_pinned]
    if q:
        needle = q.strip().lower()
        items = [
            item
            for item in items
            if needle in item.name.lower()
            or any(
                needle in f"{s.brand or ''} {s.line or ''} {s.colorway or ''}".lower()
                for s in item.swatches
            )
        ]

    body = SavedPalettesResponse(items=items).model_dump_json()
    etag_seed = f"{scope}:{int(pinned)}:{body}"
    computed_etag = f'W/"{hashlib.sha256(etag_seed.encode("utf-8")).hexdigest()[:16]}"'
    etag = computed_etag if (pinned or q) else (resp.headers.get("etag") or computed_etag)
    return Response(
        content=body,
        status_code=status.HTTP_200_OK,
        media_type="application/json",
        headers={
            "ETag": etag,
            "Cache-Control": resp.headers.get("cache-control", "private, max-age=0, must-revalidate"),
            "Vary": "X-Handoff-Token, Accept-Encoding",
        },
    )


@router.get("/search")
async def proxy_yarn_search(
    request: Request,
    customer=Depends(get_current_customer),
    http_client: httpx.AsyncClient = Depends(get_yarn_api_client),
) -> Response:
    cfg = _load_settings()
    if not cfg.HANDOFF_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="HANDOFF_SECRET is not configured",
        )

    service_token = sign_handoff_token(
        payload={"sub": str(customer.id), "email": customer.email},
        secret=cfg.HANDOFF_SECRET,
        ttl_seconds=60,
        audience="yarn_api",
        scope="yarns_read",
    )
    try:
        resp = await http_client.get(
            "/yarns/search",
            params=list(request.query_params.multi_items()),
            headers={"X-Handoff-Token": service_token},
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach YarnAPI search service",
        ) from exc

    out_headers: dict[str, str] = {}
    for header in ("etag", "cache-control", "vary"):
        if val := resp.headers.get(header):
            out_headers[header] = val

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type=resp.headers.get("content-type", "application/json"),
        headers=out_headers,
    )
