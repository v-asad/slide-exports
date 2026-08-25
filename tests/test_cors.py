"""CORS behaviour.

Each case here was an observed failure: a browser reports all of them as
"CORS error" regardless of the underlying cause, so they are pinned down.
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.fixtures import deck

PREFLIGHT = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost:3000",
        "http://localhost:3001",   # a dev server that moved port
        "http://127.0.0.1:3000",   # a different origin to localhost
        "http://localhost:5173",
        "https://localhost:3000",
        "http://[::1]:3000",
    ],
)
def test_loopback_origins_pass_preflight(client, origin):
    r = client.options("/export?format=pdf", headers={"Origin": origin, **PREFLIGHT})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == origin


def test_foreign_origin_is_refused(client):
    r = client.options(
        "/export?format=pdf", headers={"Origin": "https://evil.example.com", **PREFLIGHT}
    )
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers


def test_any_request_header_is_allowed(client):
    """Listing headers explicitly breaks preflight the first time the client
    adds an auth or tracing header."""
    r = client.options(
        "/export?format=pdf",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,authorization,x-trace-id",
        },
    )
    assert r.status_code == 200


def test_error_responses_still_carry_cors_headers(client):
    """A 400 raised deep in the stack must not surface to the browser as a
    generic CORS failure."""
    r = client.post("/export?format=pdf", json={"title": "x"}, headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 400
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_413_short_circuit_carries_cors_headers(client):
    """The body-size guard returns without reaching the router; it sits inside
    the CORS layer so the client still sees a 413 rather than a CORS error."""
    r = client.post(
        "/export?format=pdf",
        content=b"{}",
        headers={
            "Origin": "http://localhost:3000",
            "Content-Type": "application/json",
            "Content-Length": str(999 * 1024 * 1024),
        },
    )
    assert r.status_code == 413
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_download_filename_is_readable_by_js(client):
    """Without expose_headers the fetch succeeds but JS cannot read the
    filename, so downloads land as "download" with no extension."""
    r = client.options("/export?format=thumbnail", headers={"Origin": "http://localhost:3000", **PREFLIGHT})
    assert r.status_code == 200
    r = client.post("/export?format=thumbnail", json=deck(1), headers={"Origin": "http://localhost:3000"})
    exposed = r.headers.get("access-control-expose-headers", "")
    assert "Content-Disposition" in exposed


def test_health_reports_cors_config(client):
    cors = client.get("/health").json()["cors"]
    assert cors["origin_regex"] and "localhost" in cors["origin_regex"]
    assert cors["credentials"] is False
