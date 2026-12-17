"""CORS allowlist: the NEXUS workspace origin is a first-party browser app.

The allowlist stays exact (no wildcard, no trailing slash). Signed image links (R-035) keep
using only the operator's APP_CORS_ORIGINS, so the first-party CORS origin does not widen the
preview-origin guard.
"""
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app import config
from app.main import app

NEXUS_ORIGIN = "https://neural-network-justinhblee-9540.vercel.app"


def test_nexus_origin_is_allowed_by_default():
    assert NEXUS_ORIGIN in config.FIRST_PARTY_CORS_ORIGINS
    assert NEXUS_ORIGIN in config.CORS_ALLOW_ORIGINS


def test_cors_allow_origins_keeps_exact_operator_origins_without_duplicates():
    origins = config.cors_allow_origins((
        "https://ai-studio-site-853.pages.dev/",
        "  ",
        NEXUS_ORIGIN,
        "https://ai-studio-site-853.pages.dev",
    ))
    assert origins == (NEXUS_ORIGIN, "https://ai-studio-site-853.pages.dev")
    assert all("*" not in origin for origin in origins)


def test_preview_origin_guard_is_not_widened_by_the_first_party_allowlist():
    if NEXUS_ORIGIN not in config.APP_CORS_ORIGINS:
        assert NEXUS_ORIGIN not in config.PREVIEW_ALLOWED_ORIGINS
    assert set(config.PREVIEW_ALLOWED_ORIGINS) <= {origin.rstrip("/") for origin in config.APP_CORS_ORIGINS}


def test_app_serves_cors_headers_for_the_nexus_origin():
    middleware = [item for item in app.user_middleware if item.cls is CORSMiddleware]
    assert middleware, "CORS middleware must be installed"
    allow_origins = middleware[0].kwargs["allow_origins"]
    assert NEXUS_ORIGIN in allow_origins
    assert "*" not in allow_origins
    client = TestClient(app)
    response = client.get("/health", headers={"Origin": NEXUS_ORIGIN})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == NEXUS_ORIGIN
    preflight = client.options(
        "/health",
        headers={"Origin": NEXUS_ORIGIN, "Access-Control-Request-Method": "GET"},
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == NEXUS_ORIGIN


def test_unknown_origin_is_not_reflected():
    client = TestClient(app)
    response = client.get("/health", headers={"Origin": "https://evil.example"})
    assert response.headers.get("access-control-allow-origin") is None
