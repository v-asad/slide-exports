"""Runtime settings, read from the environment once at import.

Mirrors the posture of the Node routes in app/api: everything the service needs
is an env var with a working default, and a missing capability degrades to a
clear error rather than a crash.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


# Any localhost / loopback port. A dev server that moves from 3000 to 3001, or
# is reached on 127.0.0.1 rather than localhost, is a different origin to the
# browser — pinning one of them is the usual source of a surprise CORS failure.
DEFAULT_ORIGIN_REGEX = r"https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?"


def _origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "").strip()
    if raw == "*":
        return ["*"]
    return [o.strip() for o in raw.split(",") if o.strip()]


def _origin_regex() -> str:
    if "*" in _origins():
        return ""
    return os.environ.get("CORS_ORIGIN_REGEX", DEFAULT_ORIGIN_REGEX).strip()


def _bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # Playwright drives the installed Chrome by default — same engine the Node
    # export route shells out to, without a separate browser download.
    browser_channel: str = os.environ.get("BROWSER_CHANNEL", "chrome").strip()
    browser_executable: str = os.environ.get("BROWSER_EXECUTABLE", "").strip()

    max_slides: int = _int("MAX_SLIDES", 200)
    max_body_bytes: int = _int("MAX_BODY_MB", 64) * 1024 * 1024
    render_concurrency: int = _int("RENDER_CONCURRENCY", 4)
    render_timeout_ms: int = _int("RENDER_TIMEOUT_MS", 120_000)
    font_settle_ms: int = _int("FONT_SETTLE_MS", 1_500)

    cors_origins: list[str] = field(default_factory=_origins)
    cors_origin_regex: str = field(default_factory=_origin_regex)
    cors_allow_credentials: bool = field(default_factory=lambda: _bool("CORS_ALLOW_CREDENTIALS"))

    # The fixed stage every deck is authored against (see the canvas rules in
    # app/api/generate-html/route.ts). Not configurable: slides hard-code it.
    slide_width: int = 1920
    slide_height: int = 1080


settings = Settings()
