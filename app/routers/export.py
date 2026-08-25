"""The export endpoint.

One route handles every output. The deck goes in the body exactly as the client
holds it; the format and its options are query parameters:

    POST /export?format=pdf
    POST /export?format=png&scale=2
    POST /export?format=pptx
    POST /export?format=thumbnail&width=640
    POST /export?format=thumbnail&slide_id=7

It answers with a file and a Content-Disposition, the way the Node export route
hands bytes back to the browser.
"""
from __future__ import annotations

import io
import logging
import zipfile
from typing import Annotated

from fastapi import APIRouter, Query, Response
from playwright.async_api import Error as PlaywrightError

from .. import pptx_builder
from ..errors import ExportError
from ..renderer import renderer
from ..schemas import DeckRequest, ExportFormat, ExportOptions

log = logging.getLogger("slide-exports.export")
router = APIRouter(tags=["export"])

MEDIA = {
    ExportFormat.pdf: ("application/pdf", "pdf"),
    ExportFormat.png: ("application/zip", "zip"),
    ExportFormat.pptx: (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "pptx",
    ),
    ExportFormat.thumbnail: ("image/png", "png"),
}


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


async def guarded(coro, what: str):
    try:
        return await coro
    except ExportError:
        raise
    except PlaywrightError as exc:
        log.warning("%s failed: %s", what, exc)
        raise ExportError(f"{what} failed while rendering", status=500) from exc


def zip_pngs(deck: DeckRequest, images: list[bytes]) -> bytes:
    # Zero-padded so the ids sort in presentation order.
    pad = max(2, max(len(deck.slide_name(i)) for i in range(len(images))))
    buf = io.BytesIO()
    # Stored, not deflated: PNG is already compressed, so zipping again only
    # costs CPU.
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        for i, png in enumerate(images):
            zf.writestr(f"{deck.filename}-{deck.slide_name(i).zfill(pad)}.png", png)
    return buf.getvalue()


@router.post(
    "/export",
    summary="Export a deck as pdf, png, pptx or thumbnail",
    response_class=Response,
    responses={
        200: {
            "description": "The rendered file, per ?format",
            "content": {media: {} for media, _ in MEDIA.values()},
        }
    },
)
async def export(deck: DeckRequest, opts: Annotated[ExportOptions, Query()]) -> Response:
    media_type, ext = MEDIA[opts.format]
    themes = [deck.theme_for(i) for i in range(len(deck.slides))]
    slides = [s.html for s in deck.slides]

    if opts.format is ExportFormat.thumbnail:
        try:
            index = opts.target_index(deck)
        except ValueError as exc:
            raise ExportError(str(exc), status=400) from exc
        png = await guarded(
            renderer.thumbnail(themes[index], slides[index], opts.thumb_width), "thumbnail"
        )
        suffix = "cover" if index == 0 else f"slide-{deck.slide_name(index)}"
        return attachment(png, media_type, f"{deck.filename}-{suffix}.{ext}")

    if opts.format is ExportFormat.pdf:
        pdf = await guarded(renderer.pdf(themes, slides), "pdf export")
        return attachment(pdf, media_type, f"{deck.filename}.{ext}")

    images = await guarded(
        renderer.capture(themes, slides, opts.capture_scale), f"{opts.format.value} export"
    )
    if opts.format is ExportFormat.png:
        return attachment(zip_pngs(deck, images), media_type, f"{deck.filename}-png.{ext}")

    blob = pptx_builder.build(images, title=deck.title or "")
    return attachment(blob, media_type, f"{deck.filename}.{ext}")
