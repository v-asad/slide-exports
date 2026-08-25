"""Request-contract tests. These never touch a browser."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import DeckRequest
from tests.fixtures import deck


@pytest.fixture(scope="module")
def client():
    # No `with`: skipping the lifespan keeps these tests browser-free.
    return TestClient(app)


@pytest.mark.parametrize("path", ["/export/pdf", "/export/png", "/export/pptx", "/thumbnail"])
def test_slides_are_required(client, path):
    r = client.post(path, json={"title": "x"})
    assert r.status_code == 400
    assert "slides" in r.json()["error"]


@pytest.mark.parametrize("path", ["/export/pdf", "/export/png", "/export/pptx", "/thumbnail"])
def test_empty_deck_rejected(client, path):
    r = client.post(path, json={"slides": []})
    assert r.status_code == 400
    assert "error" in r.json()


def test_theme_must_be_resolvable(client):
    r = client.post("/export/pdf", json={"slides": [{"html": "<section/>"}]})
    assert r.status_code == 400
    assert "theme" in r.json()["error"]


def test_deck_level_theme_satisfies_slides(client):
    body = {"theme": "<style></style>", "slides": [{"html": "<section/>"}]}
    parsed = DeckRequest.model_validate(body)
    assert parsed.theme_for(0) == "<style></style>"


def test_thumbnail_index_bounds(client):
    body = deck(2)
    body["index"] = 5
    r = client.post("/thumbnail", json=body)
    assert r.status_code == 400
    # pydantic's "Value error, " prefix is stripped before it reaches the client
    assert r.json()["error"] == "index 5 is past the last slide (1)"


def test_body_size_guard(client):
    r = client.post(
        "/export/pdf",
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
