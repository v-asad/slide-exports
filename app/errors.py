"""Error shape shared with the Node routes: `{"error": "..."}` plus a status.

FastAPI's default validation response is a 422 with a `detail` array; the Next.js
client only ever reads `d.error`, so both are normalised here.
"""
from __future__ import annotations

import re

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ExportError(Exception):
    """Raised by the render path when a request cannot be fulfilled."""

    def __init__(self, message: str, status: int = 500) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _json(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def install(app: FastAPI) -> None:
    @app.exception_handler(ExportError)
    async def _export_error(_: Request, exc: ExportError) -> JSONResponse:
        return _json(exc.status, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        # pydantic prefixes messages raised from validators with "Value error, "
        msg = re.sub(r"^(Value|Assertion) error, ", "", first.get("msg", "invalid request"))
        # 400 rather than FastAPI's 422: the Node routes answer bad input with 400.
        return _json(400, f"{loc}: {msg}" if loc else msg)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "request failed"
        return _json(exc.status_code, detail)
