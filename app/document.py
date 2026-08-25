"""Builds the HTML documents the browser renders.

The slide contract comes from app/api/generate-html/route.ts: every slide is a
`<section class="slide">` on a fixed 1920x1080 canvas, decorated with CSS and
inline SVG only, and staged with a `rise` reveal animation. Two consequences
shape everything here:

* The reveal animations start at `opacity: 0`. Capturing or printing without
  neutralising them races the animation and can emit a blank element, so every
  document below disables animation rather than hoping the clock has advanced.
* Slides carry their own stylesheet. Concatenating two different themes would
  let the later `:root` win and silently restyle earlier slides, so mixed-theme
  decks are rendered one theme at a time and stitched back together.
"""
from __future__ import annotations

from typing import Iterable

from .config import settings

W, H = settings.slide_width, settings.slide_height

_FREEZE = "*,*::before,*::after{animation:none!important;transition:none!important}"

_PRINT_CSS = f"""
@page{{size:{W}px {H}px;margin:0}}
html,body{{margin:0;padding:0;background:var(--bg,#ffffff)}}
*{{-webkit-print-color-adjust:exact!important;print-color-adjust:exact!important}}
.pdf-page{{width:{W}px;height:{H}px;overflow:hidden;position:relative;
page-break-after:always;break-after:page}}
.pdf-page:last-child{{page-break-after:auto;break-after:auto}}
.pdf-page>.slide{{page-break-inside:avoid;break-inside:avoid}}
@media print{{{_FREEZE}}}
"""

_CAPTURE_CSS = f"""
html,body{{margin:0;padding:0;background:var(--bg,#ffffff)}}
.shot{{width:{W}px;height:{H}px;overflow:hidden;position:relative}}
{_FREEZE}
"""


def style_tag(theme: str) -> str:
    """Themes arrive from the app as a full `<style>…</style>` block, but a
    caller posting plain CSS should work too."""
    theme = (theme or "").strip()
    if not theme:
        return ""
    return theme if "<style" in theme.lower() else f"<style>{theme}</style>"


def _doc(head: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"{head}</head><body>{body}</body></html>"
    )


def group_by_theme(themes: Iterable[str]) -> list[tuple[str, list[int]]]:
    """Collapse identical themes wherever they appear, keeping first-seen order.
    Used for captures, where slide order does not have to survive the grouping."""
    groups: dict[str, list[int]] = {}
    for i, theme in enumerate(themes):
        groups.setdefault(theme, []).append(i)
    return list(groups.items())


def theme_runs(themes: list[str]) -> list[tuple[str, list[int]]]:
    """Collapse only *consecutive* identical themes, preserving order — the same
    grouping app/api/export-pdf/route.ts does, and what pagination requires."""
    runs: list[tuple[str, list[int]]] = []
    for i, theme in enumerate(themes):
        if runs and runs[-1][0] == theme:
            runs[-1][1].append(i)
        else:
            runs.append((theme, [i]))
    return runs


def print_document(theme: str, slides: list[str]) -> str:
    """One page per slide, sized to the canvas so Chrome does not rescale to A4."""
    pages = "\n".join(f'<div class="pdf-page">{html}</div>' for html in slides)
    return _doc(f"{style_tag(theme)}<style>{_PRINT_CSS}</style>", pages)


def capture_document(theme: str, slides: list[str]) -> str:
    """All slides stacked at full size, each one an element-screenshot target."""
    shots = "\n".join(
        f'<div class="shot" data-shot="{i}">{html}</div>' for i, html in enumerate(slides)
    )
    return _doc(f"{style_tag(theme)}<style>{_CAPTURE_CSS}</style>", shots)


def thumbnail_document(theme: str, slide: str, width: int) -> str:
    """A single slide scaled into a smaller viewport. Scaling before capture
    keeps type and SVG vector-crisp instead of downsampling a 1920px raster."""
    scale = width / W
    css = f"""
html,body{{margin:0;padding:0;overflow:hidden;background:var(--bg,#ffffff)}}
.shot{{width:{width}px;height:{round(H * scale)}px;overflow:hidden;position:relative}}
.shot>.slide{{transform:scale({scale});transform-origin:top left}}
{_FREEZE}
"""
    return _doc(f"{style_tag(theme)}<style>{css}</style>", f'<div class="shot">{slide}</div>')
