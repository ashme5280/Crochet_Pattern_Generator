import re
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.pattern import Pattern, build_pattern_orm
from schemas.pattern_ast import Terminology
from services.pattern_compiler import Handedness, RenderConfig, compile_pattern
from services.pdf_exporter import render_customized_pattern_pdf
from services.pdf_parser import parse_pdf_with_cache
from services.repository import get_pattern_ast

app = FastAPI(title="Crochet Pattern Customizer")

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
if (BASE_DIR / "static").exists():
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


def _optional_float(val: str | None) -> float | None:
    """Convert empty HTML form strings to None so CYC defaults trigger cleanly."""
    if val is None or val.strip() == "":
        return None
    return float(val)


def _parse_optional_hook(raw: str | float | None) -> float | None:
    """Reject <= 0 hook sizes as None and clamp valid sizes to [0.25, 35.0] mm."""
    if raw is None or str(raw).strip() == "":
        return None
    val = float(raw)
    if val <= 0:
        return None
    return max(0.25, min(35.0, val))


@app.get("/", response_class=HTMLResponse)
async def index(request: Request, db: AsyncSession = Depends(get_db)):
    """List saved patterns and show the PDF upload form."""
    result = await db.execute(select(Pattern).order_by(Pattern.created_at.desc()))
    patterns = result.scalars().all()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"patterns": patterns},
    )


@app.post("/patterns/upload")
async def upload_pattern(
    file: UploadFile = File(...),
    refresh: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """Parse PDF via SHA-256 disk cache + LLM/hybrid parser, validate stitch math, and save to PostgreSQL."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a valid .pdf file.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

    try:
        parsed_doc = await parse_pdf_with_cache(pdf_bytes, force_refresh=refresh)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    db_pattern = build_pattern_orm(parsed_doc, source_filename=file.filename)

    db.add(db_pattern)
    await db.commit()
    await db.refresh(db_pattern)

    return RedirectResponse(url=f"/patterns/{db_pattern.id}", status_code=303)


@app.get("/patterns/{pattern_id}", response_class=HTMLResponse)
async def view_pattern(
    request: Request,
    pattern_id: uuid.UUID,
    terminology: Terminology = Terminology.US,
    handedness: Handedness = "right",
    target_yarn_weight: str | None = None,
    target_hook_mm: str | None = None,
    user_gauge_sts: str | None = None,
    user_gauge_rows: str | None = None,
    user_swatch_size_inches: float = 4.0,
    db: AsyncSession = Depends(get_db),
):
    """Render a saved pattern dynamically using query parameters (falls back to CYC defaults if gauge omitted)."""
    pattern_ast = await get_pattern_ast(db, pattern_id)
    if pattern_ast is None:
        raise HTTPException(status_code=404, detail="Pattern not found.")

    config = RenderConfig(
        terminology=terminology,
        handedness=handedness,
        target_yarn_weight=target_yarn_weight or None,
        target_hook_mm=_parse_optional_hook(target_hook_mm),
        user_gauge_sts=_optional_float(user_gauge_sts),
        user_gauge_rows=_optional_float(user_gauge_rows),
        user_swatch_size_inches=user_swatch_size_inches,
    )
    compiled = compile_pattern(pattern_ast, config)

    return templates.TemplateResponse(
        request=request,
        name="pattern_view.html",
        context={
            "pattern_id": pattern_id,
            "pattern": compiled,
            "config": config,
        },
    )


@app.get("/patterns/{pattern_id}/pdf")
async def download_pattern_pdf(
    pattern_id: uuid.UUID,
    terminology: Terminology = Terminology.US,
    handedness: Handedness = "right",
    target_yarn_weight: str | None = None,
    target_hook_mm: str | None = None,
    user_gauge_sts: str | None = None,
    user_gauge_rows: str | None = None,
    user_swatch_size_inches: float = 4.0,
    db: AsyncSession = Depends(get_db),
):
    """Export the customized pattern and scaled supplies as a printable PDF."""
    pattern_ast = await get_pattern_ast(db, pattern_id)
    if pattern_ast is None:
        raise HTTPException(status_code=404, detail="Pattern not found.")

    config = RenderConfig(
        terminology=terminology,
        handedness=handedness,
        target_yarn_weight=target_yarn_weight or None,
        target_hook_mm=_parse_optional_hook(target_hook_mm),
        user_gauge_sts=_optional_float(user_gauge_sts),
        user_gauge_rows=_optional_float(user_gauge_rows),
        user_swatch_size_inches=user_swatch_size_inches,
    )
    compiled = compile_pattern(pattern_ast, config)
    pdf_bytes = render_customized_pattern_pdf(compiled, config)

    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", compiled.title).strip("_") or "pattern"
    filename = f"{safe_slug}_{config.terminology.value}_{config.handedness}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/patterns/{pattern_id}/compile")
async def api_compile_pattern(
    pattern_id: uuid.UUID,
    config: RenderConfig,
    db: AsyncSession = Depends(get_db),
):
    """JSON endpoint for live frontend updates when toggling US/UK, handedness, or swatch gauge."""
    pattern_ast = await get_pattern_ast(db, pattern_id)
    if pattern_ast is None:
        raise HTTPException(status_code=404, detail="Pattern not found.")

    return compile_pattern(pattern_ast, config)


@app.post("/patterns/{pattern_id}/delete")
async def delete_pattern(pattern_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    db_pattern = await db.get(Pattern, pattern_id)
    if db_pattern:
        await db.delete(db_pattern)
        await db.commit()
    return RedirectResponse(url="/", status_code=303)
