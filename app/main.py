"""slide-exports — a rendering service for HTML slide decks.

The decks come from the HTML Slides lab: each slide is a self-contained
`<section class="slide">` on a fixed 1920x1080 canvas, paired with the
stylesheet it was authored against. This service turns a posted deck into a
PDF, a set of PNGs, a PPTX, or a single cover thumbnail.

Endpoints deliberately mirror the conventions in the parent app's app/api
routes: JSON in, a file plus Content-Disposition out, and `{"error": "..."}`
with a matching status when something goes wrong.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import errors
from .config import settings
from .renderer import renderer
from .routers import exports, thumbnail

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("slide-exports")


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await renderer.start()
    except Exception as exc:  # noqa: BLE001 - degrade like the Node route's 501
        log.error("%s — export endpoints will answer 501", exc)
    yield
    await renderer.stop()


app = FastAPI(
    title="slide-exports",
    version="0.1.0",
    summary="PDF, PNG, PPTX and thumbnail rendering for HTML slide decks.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def limit_body(request: Request, call_next):
    """Hydrated decks carry base64 photographs inline, so bodies are large by
    design — but not unbounded. Rejecting on Content-Length mirrors the 413 the
    Node upload route returns."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.max_body_bytes:
        mb = settings.max_body_bytes // (1024 * 1024)
        return JSONResponse({"error": f"payload too large ({mb}MB max)"}, status_code=413)
    return await call_next(request)


errors.install(app)
app.include_router(exports.router)
app.include_router(thumbnail.router)


@app.get("/health", tags=["meta"], summary="Renderer status")
async def health() -> dict:
    return {
        "status": "ok" if renderer.ready else "degraded",
        "browser": renderer._browser.version if renderer.ready else None,  # noqa: SLF001
        "canvas": f"{settings.slide_width}x{settings.slide_height}",
        "limits": {
            "max_slides": settings.max_slides,
            "max_body_mb": settings.max_body_bytes // (1024 * 1024),
            "concurrency": settings.render_concurrency,
        },
    }
