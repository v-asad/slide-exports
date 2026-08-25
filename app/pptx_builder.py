"""PPTX assembly.

Each slide goes in as one full-bleed image of the rendered HTML. That is the
honest trade: these decks are CSS — grid, gradients, inline SVG charts,
`backdrop-filter` — and there is no lossless mapping from that to PowerPoint
shapes. Re-drawing them as native shapes would silently change the design, so
the deck arrives in PowerPoint looking exactly as authored, with the text
rasterised. Capture at 2x by default keeps type crisp on a projector.
"""
from __future__ import annotations

import io

from pptx import Presentation
from pptx.util import Emu

# PowerPoint's own 16:9 page, in EMU: 13.333in x 7.5in.
SLIDE_W = Emu(12_192_000)
SLIDE_H = Emu(6_858_000)


def build(images: list[bytes], title: str = "") -> bytes:
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    blank = prs.slide_layouts[6]

    for png in images:
        slide = prs.slides.add_slide(blank)
        slide.shapes.add_picture(io.BytesIO(png), 0, 0, width=SLIDE_W, height=SLIDE_H)

    if title:
        prs.core_properties.title = title
    prs.core_properties.author = "slide-exports"

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()
