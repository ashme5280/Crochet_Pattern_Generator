import hashlib
import json
import os
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.utils.color_delta import ciede2000
from handoff import verify_handoff_token

# Replace these with YarnAPI's real session dependency and ORM models:
# from app.db.session import get_db
# from app.models.palette import Palette, PalettePin

router = APIRouter(prefix="/api/palettes", tags=["palettes"])
PALETTE_CACHE_TTL_SECONDS = 120
PaletteScope = Literal["mine", "all"]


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
    delta_e_2000: float | None = None


class SavedPaletteDTO(BaseModel):
    id: str | int
    name: str = "Untitled Palette"
    is_pinned: bool = False
    is_mine: bool = False
    swatches: list[YarnSwatchDTO] = Field(default_factory=list)


class SavedPalettesResponse(BaseModel):
    items: list[SavedPaletteDTO] = Field(default_factory=list)


def _normalize_hex(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lstrip("#").lower()
    if len(cleaned) == 6 and all(ch in "0123456789abcdef" for ch in cleaned):
        return f"#{cleaned}"
    return None


def _normalize_etag_token(raw: str) -> str:
    token = raw.strip()
    if token.startswith(("W/", "w/")):
        token = token[2:].strip()
    return token.strip('"')


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    target = _normalize_etag_token(etag)
    for part in if_none_match.split(","):
        candidate = part.strip()
        if candidate == "*":
            return True
        if _normalize_etag_token(candidate) == target:
            return True
    return False


def _cache_key(
    customer_id: str,
    scope: PaletteScope,
    pinned: bool,
    q: str | None,
    target_hex: str | None,
) -> str:
    normalized_q = (q or "").strip().lower()
    return (
        f"yarn_api:palettes:{customer_id}:scope={scope}:"
        f"pinned={int(pinned)}:q={normalized_q}:hex={target_hex or ''}"
    )


def _try_int_or_uuid(raw: str) -> Any:
    try:
        return int(raw)
    except ValueError:
        return raw


async def verify_handoff_auth(
    x_handoff_token: str | None = Header(default=None, alias="X-Handoff-Token"),
) -> dict[str, Any]:
    if not x_handoff_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing handoff token")
    secret = os.environ.get("HANDOFF_SECRET") or os.environ.get("PALETTE_HANDOFF_SECRET") or ""
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Handoff secret not configured",
        )
    try:
        return verify_handoff_token(
            x_handoff_token,
            secret,
            expected_audience="yarn_api",
            expected_scope="palettes_read",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


def get_db():
    raise NotImplementedError("Wire get_db to YarnAPI's database session dependency.")


def get_optional_redis():
    return None


async def fetch_palettes(
    db: Any,
    customer_id: str,
    *,
    scope: PaletteScope = "all",
    pinned_only: bool = False,
    search_query: str | None = None,
) -> list[Any]:
    customer_key = _try_int_or_uuid(customer_id)
    owner_col = getattr(Palette, "customer_id", None) or getattr(Palette, "owner_id")

    pinned_ids_subq = select(PalettePin.palette_id).where(PalettePin.customer_id == customer_key)
    pinned_rows = await db.execute(pinned_ids_subq)
    pinned_set = {str(row[0]) for row in pinned_rows.all()}

    stmt = select(Palette).options(selectinload(Palette.swatches))
    if scope == "mine":
        stmt = stmt.where(owner_col == customer_key)
    else:
        stmt = stmt.where(or_(Palette.is_public.is_(True), owner_col == customer_key))

    if pinned_only:
        if not pinned_set:
            return []
        stmt = stmt.where(Palette.id.in_(pinned_ids_subq))

    if search_query:
        stmt = stmt.where(Palette.name.ilike(f"%{search_query}%"))

    result = await db.execute(stmt)
    palettes = list(result.scalars().unique().all())

    for p in palettes:
        p.is_pinned = str(p.id) in pinned_set

    return palettes


@router.get("/saved", response_model=SavedPalettesResponse)
async def list_saved_palettes(
    response: Response,
    customer_id: str = Query(..., min_length=1),
    scope: PaletteScope = Query(default="all"),
    pinned: bool = Query(default=False),
    q: str | None = Query(default=None, max_length=120),
    target_hex: str | None = Query(
        default=None,
        description="Optional hex for CIEDE2000 swatch ranking",
    ),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    claims: dict[str, Any] = Depends(verify_handoff_auth),
    db=Depends(get_db),
    redis=Depends(get_optional_redis),
) -> SavedPalettesResponse | Response:
    if str(claims.get("sub", "")) != str(customer_id):
        raise HTTPException(status_code=403, detail="Customer mismatch in handoff token")

    normalized_target = _normalize_hex(target_hex)
    if target_hex and not normalized_target:
        raise HTTPException(status_code=422, detail="target_hex must be a 6-digit hex color")

    key = _cache_key(str(customer_id), scope, pinned, q, normalized_target)
    cached_payload: dict[str, Any] | None = None

    if redis is not None:
        raw_cached = await redis.get(key)
        if raw_cached:
            cached_payload = json.loads(raw_cached)

    if cached_payload is None:
        palettes = await fetch_palettes(
            db,
            customer_id=str(customer_id),
            scope=scope,
            pinned_only=pinned,
            search_query=q.strip() if q else None,
        )

        items: list[SavedPaletteDTO] = []
        for p in palettes:
            swatches: list[YarnSwatchDTO] = []
            for s in (getattr(p, "swatches", None) or []):
                hex_val = _normalize_hex(getattr(s, "hex", None)) or "#e5e7eb"
                delta_e = (
                    round(ciede2000(normalized_target, hex_val), 2)
                    if normalized_target
                    else None
                )
                swatches.append(
                    YarnSwatchDTO(
                        id=getattr(s, "yarn_id", None) or getattr(s, "id", None),
                        brand=getattr(s, "brand", None),
                        line=getattr(s, "line", None),
                        colorway=getattr(s, "colorway", None),
                        name=getattr(s, "colorway", None),
                        weight=getattr(s, "weight", None),
                        hex=hex_val,
                        skein_yards=getattr(s, "skein_yards", None),
                        skein_grams=getattr(s, "skein_grams", None),
                        delta_e_2000=delta_e,
                    )
                )

            if normalized_target:
                swatches.sort(
                    key=lambda sw: sw.delta_e_2000 if sw.delta_e_2000 is not None else 999.0
                )

            owner_id = getattr(p, "customer_id", None) or getattr(p, "owner_id", None)
            items.append(
                SavedPaletteDTO(
                    id=getattr(p, "id", ""),
                    name=getattr(p, "name", None) or "Untitled Palette",
                    is_pinned=bool(getattr(p, "is_pinned", False)),
                    is_mine=str(owner_id) == str(customer_id) if owner_id is not None else False,
                    swatches=swatches,
                )
            )

        cached_payload = SavedPalettesResponse(items=items).model_dump()
        if redis is not None:
            await redis.set(
                key,
                json.dumps(cached_payload, separators=(",", ":")),
                ex=PALETTE_CACHE_TTL_SECONDS,
            )

    canonical_json = json.dumps(cached_payload, separators=(",", ":"), sort_keys=True)
    etag = f'W/"{hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()[:16]}"'
    headers = {
        "ETag": etag,
        "Cache-Control": f"private, max-age={PALETTE_CACHE_TTL_SECONDS}",
        "Vary": "X-Handoff-Token",
    }

    if _etag_matches(if_none_match, etag):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)

    response.headers.update(headers)
    return SavedPalettesResponse.model_validate(cached_payload)
