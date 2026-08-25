"""Request models.

The payload mirrors what app/hslides/page.tsx already posts to
/api/export-pdf — `{ title, slides: [{ html, theme }] }` — so the Next.js client
can call this service without reshaping anything. Each slide carries the
stylesheet it was authored against, which is deliberate in the parent app: a
partial edit that replaces the shared theme must not break untouched slides.
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import settings


class Slide(BaseModel):
    html: str = Field(..., description="One <section class='slide'> at 1920x1080.")
    theme: Optional[str] = Field(
        None, description="The slide's stylesheet. Falls back to the deck-level theme."
    )

    @field_validator("html")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("slide html is empty")
        return v


class DeckRequest(BaseModel):
    title: Optional[str] = None
    theme: Optional[str] = Field(
        None, description="Shared stylesheet, used for any slide that omits its own."
    )
    slides: list[Slide] = Field(..., min_length=1, description="Slides in presentation order.")

    @field_validator("slides")
    @classmethod
    def _bounded(cls, v: list[Slide]) -> list[Slide]:
        if len(v) > settings.max_slides:
            raise ValueError(f"too many slides (max {settings.max_slides})")
        return v

    @model_validator(mode="after")
    def _themed(self) -> "DeckRequest":
        missing = [i + 1 for i, s in enumerate(self.slides) if not (s.theme or self.theme)]
        if missing:
            raise ValueError(
                f"slide {missing[0]} has no theme — send it per slide or as a deck-level theme"
            )
        return self

    def theme_for(self, index: int) -> str:
        return self.slides[index].theme or self.theme or ""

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

    @model_validator(mode="after")
    def _in_range(self) -> "ThumbnailRequest":
        if self.index >= len(self.slides):
            raise ValueError(f"index {self.index} is past the last slide ({len(self.slides) - 1})")
        return self
