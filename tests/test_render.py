"""End-to-end tests that drive a real browser.

Skipped automatically when no Chrome can be launched, so the contract tests
still run on a machine without one.
"""
import io
import re
import struct
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.renderer import renderer
from tests.fixtures import deck, legacy_deck, mixed_deck


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # lifespan launches the browser
        if not renderer.ready:
            pytest.skip("no browser available")
        yield c


def png_size(blob: bytes) -> tuple[int, int]:
    assert blob[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    return struct.unpack(">II", blob[16:24])


def pdf_pages(blob: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", blob))


def test_pdf_is_paginated_at_canvas_size(client):
    r = client.post("/export?format=pdf", json=deck(3))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == 'attachment; filename="Q3 Review  Halden.pdf"'
    body = r.content
    assert body[:5] == b"%PDF-"
    assert pdf_pages(body) == 3
    # 1920x1080 CSS px at 96dpi = 1440x810pt. Anything else means Chrome
    # fell back to A4 and the slides were rescaled.
    box = re.search(rb"/MediaBox\s*\[([^\]]*)\]", body).group(1).split()
    assert [round(float(v)) for v in box] == [0, 0, 1440, 810]


def test_pdf_keeps_text_selectable(client):
    body = client.post("/export?format=pdf", json=deck(1)).content
    # A font program embedded means real text, not a screenshot of text.
    assert b"/FontFile2" in body or b"/FontFile3" in body


def test_png_zip_holds_one_image_per_slide(client):
    r = client.post("/export?format=png", json=deck(3))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        names = zf.namelist()
        # ids are zero-padded so the files sort in presentation order
        assert names == [f"Q3 Review  Halden-{i:02d}.png" for i in (1, 2, 3)]
        for name in names:
            assert png_size(zf.read(name)) == (1920, 1080)


def test_png_scale_multiplies_pixels(client):
    r = client.post("/export?format=png&scale=2", json=deck(1))
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        assert png_size(zf.read(zf.namelist()[0])) == (3840, 2160)


def test_pptx_is_widescreen_with_one_slide_each(client):
    r = client.post("/export?format=pptx", json=deck(2))
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        names = zf.namelist()
        assert "ppt/slides/slide1.xml" in names and "ppt/slides/slide2.xml" in names
        assert "ppt/slides/slide3.xml" not in names
        presentation = zf.read("ppt/presentation.xml").decode()
        assert 'sldSz cx="12192000" cy="6858000"' in presentation  # 13.333x7.5in
        assert sum(n.startswith("ppt/media/") for n in names) == 2


def test_thumbnail_returns_the_cover_at_the_requested_width(client):
    r = client.post("/export?format=thumbnail&width=640", json=deck(4))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "image/png"
    assert "cover" in r.headers["content-disposition"]
    assert png_size(r.content) == (640, 360)


def test_thumbnail_can_target_another_slide(client):
    r = client.post("/export?format=thumbnail&index=2", json=deck(4))
    assert r.status_code == 200
    assert "slide-3" in r.headers["content-disposition"]

    # …and by the client's own id
    r = client.post("/export?format=thumbnail&slide_id=4", json=deck(4))
    assert r.status_code == 200
    assert "slide-4" in r.headers["content-disposition"]


def test_reveal_animation_does_not_capture_blank(client):
    """The heading starts at opacity 0 under a `rise` animation. If the capture
    raced it, the slide would come back as flat background."""
    from PIL import Image

    r = client.post("/export?format=thumbnail&width=960", json=deck(1))
    img = Image.open(io.BytesIO(r.content)).convert("RGB")
    # The heading is near-white (#F1F0EC) on a near-black ground, and it is the
    # only light element inside .r1 — so light pixels prove the reveal finished.
    light = sum(1 for px in img.getdata() if min(px) > 200)
    assert light > 200, f"heading did not render ({light} light pixels) — reveal not frozen"


def test_mixed_theme_deck_keeps_every_slide_on_its_own_stylesheet(client):
    """Slides 1 and 3 are dark, slide 2 is light. Concatenating the stylesheets
    would let the last :root win and turn the dark slides light."""
    from PIL import Image

    r = client.post("/export?format=png", json=mixed_deck())
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        shades = []
        for name in sorted(zf.namelist()):
            img = Image.open(io.BytesIO(zf.read(name))).convert("RGB")
            shades.append(sum(img.getpixel((10, 10))) / 3)
    assert shades[0] < 60, "slide 1 should be dark"
    assert shades[1] > 200, "slide 2 should be light"
    assert shades[2] < 60, "slide 3 should still be dark"


def test_zip_names_follow_client_slide_ids(client):
    body = deck(2)
    body["slides"][0]["id"] = 41
    body["slides"][1]["id"] = 7
    r = client.post("/export?format=png", json=body)
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        assert zf.namelist() == ["Q3 Review  Halden-41.png", "Q3 Review  Halden-07.png"]


def test_legacy_payload_still_renders(client):
    r = client.post("/export?format=pdf", json=legacy_deck(2))
    assert r.status_code == 200, r.text
    assert pdf_pages(r.content) == 2


def test_mixed_theme_pdf_keeps_page_order(client):
    body = client.post("/export?format=pdf", json=mixed_deck()).content
    assert pdf_pages(body) == 3
