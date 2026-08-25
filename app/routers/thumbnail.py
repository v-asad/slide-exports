"""Cover thumbnail.

Separate from /export/png on purpose: this is the one a gallery calls for every
deck, so it renders a single slide at the requested width instead of capturing
the whole deck and throwing the rest away.
"""
from __future__ import annotations

from fastapi import APIRouter, Response

from ..renderer import renderer
from ..schemas import ThumbnailRequest
from .exports import attachment, guarded

router = APIRouter(tags=["thumbnail"])


@router.post(
    "/thumbnail",
    summary="The cover slide as a PNG (any slide via index)",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
async def thumbnail(req: ThumbnailRequest) -> Response:
    png = await guarded(
        renderer.thumbnail(req.theme_for(req.index), req.slides[req.index].html, req.width),
        "thumbnail",
    )
    suffix = "cover" if req.index == 0 else f"slide-{req.slide_name(req.index)}"
    return attachment(png, "image/png", f"{req.filename}-{suffix}.png")
