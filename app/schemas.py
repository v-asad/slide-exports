"""Request models.

The payload is the deck shape the client sends:

    { "slideCount": 12, "theme": "…css…", "slides": [ { "id": 1, "html": "…" } ] }

`theme` is one deck-wide stylesheet and the slides are ordered `{id, html}`.
A per-slide `theme` is still accepted so the existing Next.js export call
(`slides: [{html, theme}]`) keeps working against the same endpoints.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import ClassVar, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


class ExportFormat(str, Enum):
    pdf = "pdf"
    png = "png"
    pptx = "pptx"
    thumbnail = "thumbnail"


class ExportOptions(BaseModel):
    """Everything that shapes the output, taken from the query string so the
    body stays exactly the deck the client already holds.

    Options are left as None until the format is known, so an option that was
    never sent can be told apart from one sent at its default — that is what
    lets an inapplicable option be reported rather than silently ignored.
    """

    model_config = ConfigDict(extra="forbid")  # catches ?fromat=pdf

    format: ExportFormat
    scale: Optional[float] = Field(None, ge=0.25, le=3.0, description="png, pptx: pixel ratio.")
    width: Optional[int] = Field(None, ge=320, le=1920, description="thumbnail: output width.")
    index: Optional[int] = Field(None, ge=0, description="thumbnail: 0-based slide position.")
    slide_id: Optional[int] = Field(None, description="thumbnail: select by the client's slide id.")

    # Which options mean anything for which format. ClassVar keeps pydantic from
    # treating these lookup tables as fields.
    APPLIES: ClassVar[dict[str, tuple[ExportFormat, ...]]] = {
        "scale": (ExportFormat.png, ExportFormat.pptx),
        "width": (ExportFormat.thumbnail,),
        "index": (ExportFormat.thumbnail,),
        "slide_id": (ExportFormat.thumbnail,),
    }
    DEFAULT_SCALE: ClassVar[dict[ExportFormat, float]] = {
        ExportFormat.png: 1.0,
        ExportFormat.pptx: 2.0,
    }

    @model_validator(mode="after")
    def _options_match_format(self) -> "ExportOptions":
        for name, formats in self.APPLIES.items():
            if getattr(self, name) is not None and self.format not in formats:
                allowed = " or ".join(f"format={f.value}" for f in formats)
                raise ValueError(f"{name} applies to {allowed}, not format={self.format.value}")
        if self.index is not None and self.slide_id is not None:
            raise ValueError("send index or slide_id, not both")
        return self

    @property
    def capture_scale(self) -> float:
        return self.scale if self.scale is not None else self.DEFAULT_SCALE.get(self.format, 1.0)

    @property
    def thumb_width(self) -> int:
        return self.width if self.width is not None else 1280

    def target_index(self, deck: DeckRequest) -> int:
        """Resolve which slide a thumbnail wants, by id or by position."""
        if self.slide_id is not None:
            match = [i for i, sl in enumerate(deck.slides) if sl.id == self.slide_id]
            if not match:
                raise ValueError(f"no slide with id {self.slide_id}")
            return match[0]
        index = self.index or 0
        if index >= len(deck.slides):
            raise ValueError(f"index {index} is past the last slide ({len(deck.slides) - 1})")
        return index
