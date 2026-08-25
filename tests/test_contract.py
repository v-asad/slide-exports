"""Request-contract tests for POST /export. These never touch a browser."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import DeckRequest, ExportOptions
from tests.fixtures import deck, legacy_deck

FORMATS = ["pdf", "png", "pptx", "thumbnail"]


@pytest.fixture(scope="module")
def client():
    # No `with`: skipping the lifespan keeps these tests browser-free.
    return TestClient(app)


@pytest.mark.parametrize("fmt", FORMATS)
def test_slides_are_required(client, fmt):
    r = client.post(f"/export?format={fmt}", json={"title": "x", "theme": "x"})
    assert r.status_code == 400
    assert "slides" in r.json()["error"]


@pytest.mark.parametrize("fmt", FORMATS)
def test_empty_deck_rejected(client, fmt):
    r = client.post(f"/export?format={fmt}", json={"theme": "x", "slides": []})
    assert r.status_code == 400
    assert "error" in r.json()


def test_format_is_required(client):
    r = client.post("/export", json=deck(1))
    assert r.status_code == 400
    assert r.json()["error"] == "query.format: Field required"


def test_unknown_format_rejected(client):
    r = client.post("/export?format=gif", json=deck(1))
    assert r.status_code == 400
    assert "'pdf', 'png', 'pptx'" in r.json()["error"]


def test_unknown_query_param_rejected(client):
    """extra=forbid turns a typo into a 400 instead of a silently ignored option."""
    r = client.post("/export?format=pdf&scaale=2", json=deck(1))
    assert r.status_code == 400


@pytest.mark.parametrize(
    "query,expected",
    [
        ("format=pdf&width=640", "width applies to format=thumbnail, not format=pdf"),
        ("format=pdf&scale=2", "scale applies to format=png or format=pptx, not format=pdf"),
        ("format=thumbnail&scale=2", "scale applies to format=png or format=pptx, not format=thumbnail"),
        ("format=png&width=640", "width applies to format=thumbnail, not format=png"),
        ("format=thumbnail&index=1&slide_id=2", "send index or slide_id, not both"),
    ],
)
def test_options_must_match_the_format(client, query, expected):
    r = client.post(f"/export?{query}", json=deck(2))
    assert r.status_code == 400
    assert r.json()["error"] == f"query: {expected}"


def test_scale_defaults_per_format():
    assert ExportOptions(format="png").capture_scale == 1.0
    assert ExportOptions(format="pptx").capture_scale == 2.0
    assert ExportOptions(format="png", scale=3).capture_scale == 3.0


def test_theme_must_be_resolvable(client):
    r = client.post("/export?format=pdf", json={"slides": [{"html": "<div/>"}]})
    assert r.status_code == 400
    assert "theme" in r.json()["error"]


def test_deck_level_theme_satisfies_slides():
    parsed = DeckRequest.model_validate({"theme": ".a{}", "slides": [{"html": "<div/>"}]})
    assert parsed.theme_for(0) == ".a{}"


def test_slide_count_must_match_the_array(client):
    body = deck(2)
    body["slideCount"] = 5
    r = client.post("/export?format=pdf", json=body)
    assert r.status_code == 400
    assert r.json()["error"] == "slideCount is 5 but 2 slides were sent"


def test_slide_count_is_optional():
    body = deck(2)
    del body["slideCount"]
    assert DeckRequest.model_validate(body).slideCount is None


def test_ids_drive_output_names():
    parsed = DeckRequest.model_validate(
        {"theme": "x", "slides": [{"id": 7, "html": "a"}, {"id": 9, "html": "b"}]}
    )
    assert [parsed.slide_name(i) for i in (0, 1)] == ["7", "9"]


def test_ids_are_optional_and_fall_back_to_position():
    parsed = DeckRequest.model_validate(deck(2, ids=False))
    assert [parsed.slide_name(i) for i in (0, 1)] == ["1", "2"]


def test_thumbnail_index_bounds(client):
    r = client.post("/export?format=thumbnail&index=5", json=deck(2))
    assert r.status_code == 400
    assert r.json()["error"] == "index 5 is past the last slide (1)"


def test_thumbnail_selects_by_slide_id(client):
    parsed = DeckRequest.model_validate(deck(3))
    assert ExportOptions(format="thumbnail", slide_id=3).target_index(parsed) == 2

    r = client.post("/export?format=thumbnail&slide_id=99", json=deck(3))
    assert r.status_code == 400
    assert r.json()["error"] == "no slide with id 99"


def test_legacy_per_slide_theme_still_accepted():
    parsed = DeckRequest.model_validate(legacy_deck(2))
    assert parsed.theme == ""
    assert parsed.theme_for(0).strip().startswith("*{margin:0")


def test_body_size_guard(client):
    r = client.post(
        "/export?format=pdf",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(999 * 1024 * 1024)},
    )
    assert r.status_code == 413
    assert "too large" in r.json()["error"]


def test_filename_sanitising_matches_node():
    # The Node route strips with an ASCII-only \w; Python's \w would keep "·".
    # It removes the character without closing the gap, so the doubled space
    # here is the Node behaviour reproduced exactly, not a bug in the port.
    assert DeckRequest.model_validate(deck(1)).filename == "Q3 Review  Halden"
    body = deck(1)
    body["title"] = "···"
    assert DeckRequest.model_validate(body).filename == "deck"


def test_health_reports_limits(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["canvas"] == "1920x1080"
