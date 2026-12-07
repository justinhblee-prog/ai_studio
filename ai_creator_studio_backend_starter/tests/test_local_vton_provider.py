"""Local PC engine provider (demo / PoC only): request building, polling, the pseudo output host and the policy gates, tested OFFLINE
(every HTTP answer is faked with httpx.MockTransport; no engine, no GPU, no network)."""
import asyncio

import httpx
import pytest

from app import config, cost_cap, output_store
from app.providers import local_vton
from app.providers.base import ProviderAdapterError

REAL_CLIENT = httpx.AsyncClient
JOB_ID = "0123456789abcdef0123456789abcdef"
PAYLOAD = {"workspace_id": "ws-test", "model_item_id": "item-model", "garment_item_id": "item-garment", "category": "auto"}


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(config, "LOCAL_VTON_BASE_URL", "http://engine.test:8900")
    monkeypatch.setattr(config, "LOCAL_VTON_TOKEN", "offline-test-value")
    monkeypatch.setattr(config, "PROVIDER_MODE", "local_vton")
    monkeypatch.setattr(local_vton, "_read_item", lambda payload, side: b"picture-" + side.encode())
    seen = []

    def install(handler):
        def fake_client(**kwargs):
            return REAL_CLIENT(transport=httpx.MockTransport(lambda request: (seen.append(request), handler(request))[1]), **kwargs)
        monkeypatch.setattr(local_vton.httpx, "AsyncClient", fake_client)
        return seen
    return install


def test_construction_needs_a_base_address_and_the_known_model(monkeypatch):
    monkeypatch.setattr(config, "LOCAL_VTON_BASE_URL", "")
    with pytest.raises(RuntimeError, match="not configured"):
        local_vton.LocalVtonProvider()
    monkeypatch.setattr(config, "LOCAL_VTON_BASE_URL", "http://engine.test:8900")
    with pytest.raises(RuntimeError):
        local_vton.LocalVtonProvider("something-else")
    assert local_vton.LocalVtonProvider().model == "fashn-vton-1.5"


def test_only_library_pictures_and_no_edits(engine):
    provider = local_vton.LocalVtonProvider()
    provider.validate_request(PAYLOAD)
    with pytest.raises(ValueError):
        provider.validate_request({"workspace_id": "ws-test", "model_image_url": "https://x.test/a.png", "garment_image_url": "https://x.test/b.png"})
    with pytest.raises(ValueError):
        provider.validate_request({**PAYLOAD, "edit": {"kind": "color", "value": "#ff0000"}})
    assert provider.needs_public_input_urls is False


@pytest.mark.parametrize("category, sent", [("tops", "tops"), ("bottoms", "bottoms"), ("one-pieces", "one-pieces"), ("outerwear", "tops"), ("hat", "hat"), ("bag", "bag"), ("auto", "tops")])
def test_start_sends_both_pictures_the_token_and_the_mapped_category(engine, category, sent):
    seen = engine(lambda request: httpx.Response(200, json={"id": JOB_ID}))
    started = run(local_vton.LocalVtonProvider().start({**PAYLOAD, "category": category}))
    assert started == {"request_id": JOB_ID, "status": "running"}
    request = seen[0]
    assert request.url.path == "/jobs" and request.headers["X-Local-Token"] == "offline-test-value"
    body = request.read()
    assert b"picture-model" in body and b"picture-garment" in body and sent.encode() in body


def test_start_connection_loss_is_an_unknown_outcome_and_a_refusal_is_not(engine):
    def lost(request):
        raise httpx.ConnectError("down")
    engine(lost)
    with pytest.raises(ProviderAdapterError) as exc:
        run(local_vton.LocalVtonProvider().start(PAYLOAD))
    assert exc.value.code == "LOCAL_VTON_UNREACHABLE" and exc.value.outcome_unknown is True
    engine(lambda request: httpx.Response(429, json={"detail": "busy"}))
    with pytest.raises(ProviderAdapterError) as exc:
        run(local_vton.LocalVtonProvider().start(PAYLOAD))
    assert exc.value.code == "LOCAL_VTON_HTTP_ERROR" and exc.value.retryable is True and exc.value.outcome_unknown is False


def test_start_rejects_an_answer_without_a_valid_id(engine):
    engine(lambda request: httpx.Response(200, json={"id": "../../etc"}))
    with pytest.raises(ProviderAdapterError) as exc:
        run(local_vton.LocalVtonProvider().start(PAYLOAD))
    assert exc.value.code == "LOCAL_VTON_BAD_ANSWER"


def test_status_mapping_and_the_pseudo_output_host(engine):
    engine(lambda request: httpx.Response(200, json={"status": "succeeded"}))
    done = run(local_vton.LocalVtonProvider().status(JOB_ID))
    assert done["status"] == "succeeded" and done["output_url"] == f"https://local-vton.invalid/result/{JOB_ID}.png"
    engine(lambda request: httpx.Response(200, json={"status": "running"}))
    assert run(local_vton.LocalVtonProvider().status(JOB_ID))["status"] == "running"
    engine(lambda request: httpx.Response(200, json={"status": "failed", "error": "OutOfMemoryError"}))
    failed = run(local_vton.LocalVtonProvider().status(JOB_ID))
    assert failed["status"] == "failed" and "OutOfMemoryError" not in str(failed)
    engine(lambda request: httpx.Response(404, json={"detail": "unknown job"}))
    assert run(local_vton.LocalVtonProvider().status(JOB_ID))["status"] == "failed"
    with pytest.raises(ProviderAdapterError):
        run(local_vton.LocalVtonProvider().status("not-an-id"))


def test_output_store_maps_only_the_exact_pseudo_reference(monkeypatch):
    monkeypatch.setattr(config, "LOCAL_VTON_BASE_URL", "http://engine.test:8900")
    monkeypatch.setattr(config, "PROVIDER_MODE", "local_vton")
    assert output_store._local_vton_real_url(f"https://local-vton.invalid/result/{JOB_ID}.png") == f"http://engine.test:8900/result/{JOB_ID}.png"
    assert output_store._local_vton_real_url("https://cdn.fashn.ai/x.png") is None          # an ordinary reference is untouched
    for bad in (f"https://local-vton.invalid/result/{JOB_ID}.png?x=1", f"https://local-vton.invalid:8900/result/{JOB_ID}.png",
                f"https://user:pw@local-vton.invalid/result/{JOB_ID}.png", "https://local-vton.invalid/result/../secret.png",
                "https://local-vton.invalid/result/short.png", f"http://local-vton.invalid/result/{JOB_ID}.png"):
        with pytest.raises(output_store.OutputStoreError):
            output_store._local_vton_real_url(bad)


def test_pseudo_host_is_refused_unless_the_local_provider_is_selected(monkeypatch):
    monkeypatch.setattr(config, "LOCAL_VTON_BASE_URL", "http://engine.test:8900")
    monkeypatch.setattr(config, "PROVIDER_MODE", "mock")
    with pytest.raises(output_store.OutputStoreError):
        output_store._local_vton_real_url(f"https://local-vton.invalid/result/{JOB_ID}.png")
    monkeypatch.setattr(config, "PROVIDER_MODE", "local_vton")
    monkeypatch.setattr(config, "LOCAL_VTON_BASE_URL", "")
    with pytest.raises(output_store.OutputStoreError):
        output_store._local_vton_real_url(f"https://local-vton.invalid/result/{JOB_ID}.png")
    # and a plain http address for the allowlisted-host check is still refused as before
    with pytest.raises(output_store.OutputStoreError):
        output_store._validate_output_url("http://engine.test:8900/result/x.png")


def test_registry_keeps_the_local_engine_out_of_production():
    from app.provider_registry import ProviderPolicyError, find_capability, resolve_manual
    record = find_capability("local_vton", "fashn-vton-1.5")
    assert record is not None and record.production_eligible is False
    assert resolve_manual("local_vton", "fashn-vton-1.5", purpose="test") is record
    with pytest.raises(ProviderPolicyError) as exc:
        resolve_manual("local_vton", "fashn-vton-1.5", purpose="production")
    assert exc.value.code == "PROVIDER_NOT_PRODUCTION_READY"


def test_get_provider_selects_the_local_engine_and_real_providers_stay_blocked(engine, monkeypatch):
    from fastapi import HTTPException
    from app import main
    assert isinstance(main.get_provider(), local_vton.LocalVtonProvider)
    monkeypatch.setattr(config, "PROVIDER_MODE", "fashn")
    monkeypatch.setattr(config, "FASHN_API_KEY", "offline-test-value")
    with pytest.raises(HTTPException) as exc:
        main.get_provider()
    assert exc.value.detail["code"] == "PROVIDER_NOT_PRODUCTION_READY"


def test_the_local_engine_spends_no_money_and_skips_the_money_caps():
    assert cost_cap.unit_cost("local_vton") == 0.0 and cost_cap.bills_failed("local_vton") is False
    assert cost_cap.enforce_in_transaction(None, {"provider": "local_vton", "workspace_id": "ws-test"}) is None   # returns before touching the database
