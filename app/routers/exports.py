"""Deck export endpoints: PDF, PNG and PPTX.

All three take the same payload the Next.js client already posts to
/api/export-pdf, and all three answer with a file plus a Content-Disposition —
matching how the Node route hands bytes back to the browser.
"""
from __future__ import annotations

import io
import logging
import zipfile

from fastapi import APIRouter, Response
from playwright.async_api import Error as PlaywrightError

from .. import pptx_builder
from ..errors import ExportError
from ..renderer import renderer
from ..schemas import DeckRequest, PngRequest, PptxRequest

log = logging.getLogger("slide-exports.export")
router = APIRouter(prefix="/export", tags=["export"])


def attachment(body: bytes, media_type: str, filename: str) -> Response:
    return Response(
        content=body,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(body)),
            "Cache-Control": "no-store",
        },
    )


def parts(deck: DeckRequest) -> tuple[list[str], list[str]]:
    """Themes and slide bodies, aligned by index."""
    return [deck.theme_for(i) for i in range(len(deck.slides))], [s.html for s in deck.slides]


async def guarded(coro, what: str):
    try:
        return await coro
    except ExportError:
        raise
    except PlaywrightError as exc:
        log.warning("%s failed: %s", what, exc)
        raise ExportError(f"{what} failed while rendering", status=500) from exc


@router.post(
    "/pdf",
    summary="Paginated PDF, one 1920x1080 page per slide",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def export_pdf(deck: DeckRequest) -> Response:
    themes, slides = parts(deck)
    pdf = await guarded(renderer.pdf(themes, slides), "pdf export")
    return attachment(pdf, "application/pdf", f"{deck.filename}.pdf")


@router.post(
    "/png",
    summary="Every slide as a PNG, returned as a zip",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}}},
)
async def export_png(deck: PngRequest) -> Response:
    themes, slides = parts(deck)
    images = await guarded(renderer.capture(themes, slides, deck.scale), "png export")

    pad = max(2, max(len(deck.slide_name(i)) for i in range(len(images))))
    buf = io.BytesIO()
    # Stored, not deflated: PNG is already compressed, so zipping again only
    # costs CPU.
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        for i, png in enumerate(images):
            zf.writestr(f"{deck.filename}-{deck.slide_name(i).zfill(pad)}.png", png)
    return attachment(buf.getvalue(), "application/zip", f"{deck.filename}-png.zip")


@router.post(
    "/pptx",
    summary="PowerPoint deck, one full-bleed rendered slide per page",
    response_class=Response,
    responses={200: {"content": {"application/vnd.openxmlformats-officedocument.presentationml.presentation": {}}}},
)
async def export_pptx(deck: PptxRequest) -> Response:
    themes, slides = parts(deck)
    images = await guarded(renderer.capture(themes, slides, deck.scale), "pptx export")
    blob = pptx_builder.build(images, title=deck.title or "")
    return attachment(
        blob,
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        f"{deck.filename}.pptx",
    )
