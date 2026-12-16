"""Local PC picture -> 3D engine (demo / PoC only), tested OFFLINE: the adapter with httpx.MockTransport, and lane 5 jobs with the engine call replaced (no engine, no GPU, no network)."""
import asyncio
import json

import httpx
import pytest

from app import config
from app.providers import local_i23d
from app.providers.base import ProviderAdapterError
from app.providers.mock3d import MockImageTo3D
from tests.test_photo_steps_api import auth, env  # noqa: F401
from tests.test_three_d_jobs import client, make, picture

REAL_CLIENT = httpx.AsyncClient
GLB = asyncio.new_event_loop().run_until_complete(MockImageTo3D().convert(b"a picture"))   # a tiny valid .glb the normal checks accept


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(config, "LOCAL_I23D_BASE_URL", "http://engine.test:8901")
    monkeypatch.setattr(config, "LOCAL_I23D_TOKEN", "offline-test-value")
    seen = []

    def install(handler):
        def fake_client(**kwargs):
            return REAL_CLIENT(transport=httpx.MockTransport(lambda request: (seen.append(request), handler(request))[1]), **kwargs)
        monkeypatch.setattr(local_i23d.httpx, "AsyncClient", fake_client)
        return seen
    return install


def test_construction_needs_a_base_address(monkeypatch):
    monkeypatch.setattr(config, "LOCAL_I23D_BASE_URL", "")
    with pytest.raises(RuntimeError, match="not configured"):
        local_i23d.LocalImageTo3D()


def test_convert_sends_the_picture_and_the_token_and_returns_the_glb(engine):
    seen = engine(lambda request: httpx.Response(200, content=GLB, headers={"content-type": "model/gltf-binary"}))
    assert run(local_i23d.LocalImageTo3D().convert(b"picture-bytes")) == GLB
    request = seen[0]
    assert request.url.path == "/convert" and request.headers["X-Local-Token"] == "offline-test-value" and b"picture-bytes" in request.read()


def test_convert_refuses_an_answer_that_is_not_a_glb_and_maps_errors(engine):
    engine(lambda request: httpx.Response(200, content=b"<html>not a model</html>"))
    with pytest.raises(ProviderAdapterError) as exc:
        run(local_i23d.LocalImageTo3D().convert(b"x"))
    assert exc.value.code == "LOCAL_I23D_BAD_ANSWER"
    engine(lambda request: httpx.Response(429, json={"detail": "busy"}))
    with pytest.raises(ProviderAdapterError) as exc:
        run(local_i23d.LocalImageTo3D().convert(b"x"))
    assert exc.value.code == "LOCAL_I23D_HTTP_ERROR" and exc.value.retryable is True

    def lost(request):
        raise httpx.ConnectError("down")
    engine(lost)
    with pytest.raises(ProviderAdapterError) as exc:
        run(local_i23d.LocalImageTo3D().convert(b"x"))
    assert exc.value.code == "LOCAL_I23D_UNREACHABLE"


def test_a_job_with_the_local_engine_is_filed_as_an_estimate(env, engine, monkeypatch):
    engine(lambda request: httpx.Response(200, content=GLB))
    monkeypatch.setattr(config, "PROVIDER_MODE", "local_vton")
    pic = picture()
    r = make(pic["item_id"])
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["status"] == "succeeded" and job["provider"] == "local_i23d" and job["error_code"] is None and job["library_item_id"]
    item = client.get(f"/v1/workspaces/wa/library/{job['library_item_id']}", headers=auth("a")).json()
    assert item["kind"] == "3d" and item["media_type"] == "model/gltf-binary"
    prov = client.get(f"/v1/assets/{job['output_asset_id']}/provenance", headers=auth("a")).json()
    rows = prov["items"] if isinstance(prov, dict) else prov
    event = next(p for p in rows if p["event_type"] == "asset.three_d_output")
    details = event["details"] if "details" in event else json.loads(event["details_json"])
    assert details["mode"] == "local" and details["is_ai_generated"] is True and details["is_reconstruction"] is True and details["engine"] == "triposr"


def test_an_engine_that_is_off_gives_a_failed_job_with_a_safe_code_and_stores_nothing(env, engine, monkeypatch):
    def lost(request):
        raise httpx.ConnectError("down")
    engine(lost)
    monkeypatch.setattr(config, "PROVIDER_MODE", "local_vton")
    job = make(picture()["item_id"]).json()
    assert job["status"] == "failed" and job["error_code"] == "LOCAL_I23D_UNREACHABLE" and job["output_asset_id"] is None and job["library_item_id"] is None


def test_the_local_provider_mode_without_the_3d_engine_still_fails_closed(env, monkeypatch):
    monkeypatch.setattr(config, "PROVIDER_MODE", "local_vton")
    monkeypatch.setattr(config, "LOCAL_I23D_BASE_URL", "")
    r = make(picture()["item_id"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "THREED_PROVIDER_NOT_CONNECTED"
