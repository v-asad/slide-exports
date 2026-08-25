"""Request models.

The payload is the deck shape the client sends:

    { "slideCount": 12, "theme": "…css…", "slides": [ { "id": 1, "html": "…" } ] }

`theme` is one deck-wide stylesheet and the slides are ordered `{id, html}`.
A per-slide `theme` is still accepted so the existing Next.js export call
(`slides: [{html, theme}]`) keeps working against the same endpoints.
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import settings


class Slide(BaseModel):
    id: Optional[int] = Field(None, description="Client-side slide id, used in output filenames.")
    html: str = Field(..., description="The slide element, e.g. <div class='slide'>…</div>.")
    theme: Optional[str] = Field(
        None, description="Legacy per-slide stylesheet. Overrides the deck theme for this slide."
    )

    @field_validator("html")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("slide html is empty")
        return v


class DeckRequest(BaseModel):
    title: Optional[str] = None
    slideCount: Optional[int] = Field(  # noqa: N815 - the client sends camelCase
        None, description="Expected number of slides; checked against the array if sent."
    )
    theme: str = Field("", description="The deck stylesheet, as raw CSS or a <style> block.")
    slides: list[Slide] = Field(..., min_length=1, description="Slides in presentation order.")

    @field_validator("slides")
    @classmethod
    def _bounded(cls, v: list[Slide]) -> list[Slide]:
        if len(v) > settings.max_slides:
            raise ValueError(f"too many slides (max {settings.max_slides})")
        return v

    @model_validator(mode="after")
    def _consistent(self) -> "DeckRequest":
        # A mismatch usually means the body was truncated in transit, which is
        # worth failing loudly rather than silently exporting a short deck.
        if self.slideCount is not None and self.slideCount != len(self.slides):
            raise ValueError(
                f"slideCount is {self.slideCount} but {len(self.slides)} slides were sent"
            )
        if not self.theme.strip() and any(not (s.theme or "").strip() for s in self.slides):
            raise ValueError("theme is required — send it deck-level or on every slide")
        return self

    def theme_for(self, index: int) -> str:
        return self.slides[index].theme or self.theme

    def slide_name(self, index: int) -> str:
        """Prefer the client's own id so exported files line up with its state."""
        slide = self.slides[index]
        return str(slide.id) if slide.id is not None else str(index + 1)

    @property
    def filename(self) -> str:
        """Same sanitising the Node export route applies, including its
        ASCII-only \\w — Python's \\w would let non-Latin scripts through."""
        cleaned = re.sub(r"[^A-Za-z0-9_ -]", "", self.title or "deck")[:60].strip()
        return cleaned or "deck"


class PngRequest(DeckRequest):
    scale: float = Field(1.0, ge=0.25, le=3.0, description="Device pixel ratio for the capture.")


class PptxRequest(DeckRequest):
    scale: float = Field(2.0, ge=1.0, le=3.0, description="Capture scale; 2x keeps text crisp.")


class ThumbnailRequest(DeckRequest):
    width: int = Field(1280, ge=320, le=1920, description="Output width in pixels; 16:9 is kept.")
    index: int = Field(0, ge=0, description="Which slide to shoot. 0 is the cover.")
    slide_id: Optional[int] = Field(
        None, description="Select by the client's slide id instead of position."
    )

    @model_validator(mode="after")
    def _resolve_target(self) -> "ThumbnailRequest":
        if self.slide_id is not None:
            match = [i for i, s in enumerate(self.slides) if s.id == self.slide_id]
            if not match:
                raise ValueError(f"no slide with id {self.slide_id}")
            object.__setattr__(self, "index", match[0])
        elif self.index >= len(self.slides):
            raise ValueError(f"index {self.index} is past the last slide ({len(self.slides) - 1})")
        return self
