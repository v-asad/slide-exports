"""Browser rendering.

One Chromium is launched with the app and reused for every request; each request
gets its own context so a slide's stylesheet can never leak into the next one.
Playwright drives the *installed* Chrome by default (`channel="chrome"`), which
keeps the deployment story close to app/api/export-pdf/route.ts — that route
shells out to system Chrome rather than shipping a browser.
"""
from __future__ import annotations

import asyncio
import io
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from playwright.async_api import Browser, Error as PlaywrightError, Playwright, async_playwright

from .config import Settings, settings
from .document import (
    capture_document,
    group_by_theme,
    print_document,
    theme_runs,
    thumbnail_document,
)
from .errors import ExportError

log = logging.getLogger("slide-exports.renderer")

# Deterministic rasterisation: no subpixel colour fringing, no hinting drift
# between machines, sRGB so a deck's accent is the same hex it was authored as.
_LAUNCH_ARGS = [
    "--disable-lcd-text",
    "--font-render-hinting=none",
    "--force-color-profile=srgb",
    "--hide-scrollbars",
]


class Renderer:
    def __init__(self, cfg: Settings = settings) -> None:
        self.cfg = cfg
        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._gate = asyncio.Semaphore(cfg.render_concurrency)

    # ---- lifecycle -------------------------------------------------------
    async def start(self) -> None:
        self._pw = await async_playwright().start()
        launch: dict = {"headless": True, "args": _LAUNCH_ARGS}
        if self.cfg.browser_executable:
            launch["executable_path"] = self.cfg.browser_executable
        elif self.cfg.browser_channel:
            launch["channel"] = self.cfg.browser_channel
        try:
            self._browser = await self._pw.chromium.launch(**launch)
        except PlaywrightError as exc:
            await self.stop()
            raise RuntimeError(
                f"could not launch a browser ({launch.get('channel') or launch.get('executable_path') or 'bundled chromium'}): {exc}"
            ) from exc
        log.info("browser ready: %s", self._browser.version)

    async def stop(self) -> None:
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._pw:
            await self._pw.stop()
            self._pw = None

    @property
    def ready(self) -> bool:
        return self._browser is not None and self._browser.is_connected()

    # ---- primitives ------------------------------------------------------
    @asynccontextmanager
    async def _page(self, width: int, height: int, scale: float = 1.0) -> AsyncIterator:
        if not self.ready:
            # Mirrors the Node route's 501 when Chrome is missing: the caller can
            # still fall back to the client-side HTML export.
            raise ExportError(
                "renderer unavailable — no Chrome/Chromium could be launched", status=501
            )
        async with self._gate:
            context = await self._browser.new_context(  # type: ignore[union-attr]
                viewport={"width": width, "height": height},
                device_scale_factor=scale,
            )
            context.set_default_timeout(self.cfg.render_timeout_ms)
            page = await context.new_page()
            try:
                yield page
            finally:
                await context.close()

    async def _load(self, page, html: str) -> None:
        """Wait for webfonts before capturing. A deck that renders in a fallback
        face is still a usable export, so a slow font network degrades rather
        than failing the request."""
        try:
            await page.set_content(html, wait_until="networkidle")
        except PlaywrightError:
            log.warning("networkidle timed out; capturing with whatever loaded")
            await page.set_content(html, wait_until="load")
        try:
            await page.evaluate("() => document.fonts.ready")
        except PlaywrightError:
            pass
        if self.cfg.font_settle_ms:
            await page.wait_for_timeout(self.cfg.font_settle_ms)

    # ---- exports ---------------------------------------------------------
    async def capture(self, themes: list[str], slides: list[str], scale: float = 1.0) -> list[bytes]:
        """PNG per slide, in the order given. Slides sharing a stylesheet are
        captured in one page load, so the usual single-theme deck costs one."""
        out: list[Optional[bytes]] = [None] * len(slides)
        for theme, idx in group_by_theme(themes):
            html = capture_document(theme, [slides[i] for i in idx])
            async with self._page(self.cfg.slide_width, self.cfg.slide_height, scale) as page:
                await self._load(page, html)
                for local, original in enumerate(idx):
                    shot = page.locator(f'[data-shot="{local}"]')
                    out[original] = await shot.screenshot(type="png")
        missing = [i for i, b in enumerate(out) if b is None]
        if missing:
            raise ExportError(f"slide {missing[0] + 1} failed to render")
        return [b for b in out if b is not None]

    async def pdf(self, themes: list[str], slides: list[str]) -> bytes:
        """Paginated PDF, one 1920x1080 page per slide, with real vector text.

        A deck whose slides share one stylesheet is a single render. A deck left
        mid-restyle carries more than one, so each run is printed on its own and
        the parts are stitched — concatenating the stylesheets instead would let
        the last `:root` restyle every earlier slide.
        """
        runs = theme_runs(themes)
        parts: list[bytes] = []
        for theme, idx in runs:
            html = print_document(theme, [slides[i] for i in idx])
            async with self._page(self.cfg.slide_width, self.cfg.slide_height) as page:
                await self._load(page, html)
                parts.append(
                    await page.pdf(
                        print_background=True,
                        prefer_css_page_size=True,
                        margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                        width=f"{self.cfg.slide_width}px",
                        height=f"{self.cfg.slide_height}px",
                    )
                )
        if len(parts) == 1:
            return parts[0]

        from pypdf import PdfWriter  # only needed for mixed-theme decks

        writer = PdfWriter()
        for blob in parts:
            writer.append(io.BytesIO(blob))
        buf = io.BytesIO()
        writer.write(buf)
        writer.close()
        return buf.getvalue()

    async def thumbnail(self, theme: str, slide: str, width: int) -> bytes:
        height = round(width * self.cfg.slide_height / self.cfg.slide_width)
        html = thumbnail_document(theme, slide, width)
        async with self._page(width, height) as page:
            await self._load(page, html)
            return await page.locator(".shot").screenshot(type="png")


renderer = Renderer()
