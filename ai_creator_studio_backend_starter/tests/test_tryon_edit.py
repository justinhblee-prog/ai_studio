"""Request H (answer 87, decision 1): ``edit: {kind, value}`` on a try-on job changes the picked garment's colour / fabric / pattern before the provider sees it."""
import asyncio
import io
import json
import sqlite3
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageStat

from app import config
from app.main import app
from tests.test_garment_edit import tee
from tests.test_photo_steps_api import auth, env  # noqa: F401  (wa: owner a + viewer c, wb: owner b)
from tests.test_tryon_library_inputs import item, job

client = TestClient(app)


def tee_png(colour=(200, 60, 60)) -> bytes:
    out = io.BytesIO()
    tee(colour).save(out, "PNG")
    return out.getvalue()


def garment(colour=(200, 60, 60), name="tee"):
    r = client.post("/v1/workspaces/wa/library", headers=auth("a"), data={"kind": "garment", "name": name, "rights_confirmed": "true"}, files={"file": (f"{name}.png", tee_png(colour), "image/png")})
    assert r.status_code == 201, r.text
    return r.json()


def served(url: str) -> Image.Image:
    u = urlparse(url)
    r = client.get(f"{u.path}?{u.query}")
    assert r.status_code == 200, r.text
    return Image.open(io.BytesIO(r.content)).convert("RGB")


def mean(img, box):
    return ImageStat.Stat(img.crop(box)).mean


def dispatched(monkeypatch, body):
    """Create a job and run the worker once with a recorder provider: what the provider is handed."""
    import app.main as main
    from app import worker
    seen = {}

    class Recorder:
        name = "mock"
        model = "mock-tryon"

        async def start(self, payload):
            seen.update(payload)
            return {"request_id": "mock_r1", "status": "running"}
    created = job(body)
    assert created.status_code == 202, created.text
    monkeypatch.setattr(main, "get_provider_for_job", lambda j: Recorder())
    assert asyncio.run(worker.process_one()) is True
    return created.json(), seen


def test_colour_edit_reaches_the_provider_as_a_new_picture_and_the_original_is_untouched(env, monkeypatch):
    m, g = item("model", (10, 20, 30), "m"), garment()
    created, seen = dispatched(monkeypatch, {"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": {"kind": "color", "value": 0x2255AA}})
    assert created["edit"] == {"kind": "color", "value": 0x2255AA}, "the job records the edit"
    edited = served(seen["garment_image_url"])
    r, _, b = mean(edited, (110, 200, 190, 320))
    assert b > r + 40, "the provider got a BLUE garment"
    from app import tryon_inputs
    untouched = tryon_inputs.resolve_payload({"workspace_id": "wa", "garment_item_id": g["item_id"]}, for_provider=False)       # the same item WITHOUT the edit
    r0, _, b0 = mean(served(untouched["garment_image_url"]), (110, 200, 190, 320))
    assert r0 > b0 + 60, "the original garment is still red"
    assert urlparse(untouched["garment_image_url"]).path != urlparse(seen["garment_image_url"]).path, "the provider got a different picture"
    stored = sqlite3.connect(env["tmp"] / "a.sqlite3").execute("SELECT payload_json FROM generation_jobs WHERE job_id=?", (created["job_id"],)).fetchone()[0]
    assert json.loads(stored)["garment_item_id"] == g["item_id"], "the job still points at the ORIGINAL item"


def test_the_same_edit_gives_the_same_picture_and_a_different_edit_another(env, monkeypatch):
    g = garment()
    m = item("model", (1, 2, 3), "m")
    one = {"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": {"kind": "fabric", "value": "denim"}}
    _, a = dispatched(monkeypatch, one)
    _, b = dispatched(monkeypatch, one)
    path = lambda url: urlparse(url).path      # noqa: E731
    assert path(a["garment_image_url"]) == path(b["garment_image_url"]), "deterministic: the same edit reuses the same derived picture"
    _, c = dispatched(monkeypatch, {**one, "edit": {"kind": "fabric", "value": "knit"}})
    assert path(c["garment_image_url"]) != path(a["garment_image_url"])


def test_a_job_without_an_edit_is_unchanged(env):
    m, g = item("model", (1, 2, 3), "m"), item("garment", (4, 5, 6), "g")
    r = job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"]})
    assert r.status_code == 202 and r.json()["edit"] is None
    raw = sqlite3.connect(env["tmp"] / "a.sqlite3").execute("SELECT payload_json FROM generation_jobs WHERE job_id=?", (r.json()["job_id"],)).fetchone()[0]
    assert "edit" not in json.loads(raw), "no edit key: old requests keep their idempotency hash"


@pytest.mark.parametrize("edit", [{"kind": "color", "value": -1}, {"kind": "color", "value": True}, {"kind": "fabric", "value": "leather"},
                                  {"kind": "pattern", "value": {"name": "floral", "colour": 0}}, {"kind": "pattern", "value": "dot"}])
def test_a_bad_value_is_refused_at_creation_with_a_code(env, edit):
    m, g = item("model", (1, 2, 3), "m"), garment()
    r = job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": edit})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "EDIT_VALUE_INVALID", r.text


def test_an_unknown_kind_or_extra_field_is_a_plain_validation_error(env):
    m, g = item("model", (1, 2, 3), "m"), garment()
    assert job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": {"kind": "shape", "value": 1}}).status_code == 422
    assert job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": {"kind": "color", "value": 1, "extra": 2}}).status_code == 422


def test_a_picture_without_a_plain_background_garment_is_refused(env):
    m, g = item("model", (1, 2, 3), "m"), item("garment", (4, 5, 6), "flat")        # one solid colour: nothing to tell garment from background
    r = job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": {"kind": "color", "value": 0xFF0000}})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "EDIT_NO_GARMENT_MASK", r.text


def test_an_edit_needs_a_library_garment_not_an_address(env):
    m = item("model", (1, 2, 3), "m")
    r = job({"model_item_id": m["item_id"], "garment_image_url": "https://example.com/g.jpg", "edit": {"kind": "color", "value": 0xFF0000}})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "EDIT_NEEDS_LIBRARY_GARMENT", r.text


def upload_picture(colour, *, ws="wa", who="a", extra=None):
    out = io.BytesIO()
    Image.new("RGB", (48, 48), colour).save(out, "PNG")
    data = {"workspace_id": ws, "rights_confirmed": "true", **(extra or {})}
    r = client.post("/v1/assets/images", headers=auth(who), data=data, files={"file": ("pattern.png", out.getvalue(), "image/png")})
    assert r.status_code == 201, r.text
    return r.json()["asset_id"]


def test_an_uploaded_picture_can_be_the_pattern(env, monkeypatch):
    m, g = item("model", (1, 2, 3), "m"), garment()
    green = upload_picture((20, 170, 40))
    created, seen = dispatched(monkeypatch, {"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": {"kind": "pattern", "value": {"image": green, "scale": 0.05}}})
    assert created["edit"]["value"]["image"] == green
    got = served(seen["garment_image_url"])
    r, gr, b = mean(got, (110, 200, 190, 320))
    assert gr > r + 40 and gr > b + 40, "the provider got a GREEN-patterned garment"
    red = upload_picture((200, 30, 30))
    _, other = dispatched(monkeypatch, {"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": {"kind": "pattern", "value": {"image": red, "scale": 0.05}}})
    assert urlparse(other["garment_image_url"]).path != urlparse(seen["garment_image_url"]).path, "another picture gives another derived garment"


def test_a_pattern_picture_must_have_confirmed_rights_and_show_no_person(env):
    m, g = item("model", (1, 2, 3), "m"), garment()
    body = lambda picture: {"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "edit": {"kind": "pattern", "value": {"image": picture}}}      # noqa: E731
    person = upload_picture((90, 60, 40), extra={"depicts_person": "true", "likeness_consent": "true"})
    r = job(body(person))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "EDIT_PATTERN_RIGHTS_REQUIRED", r.text
    missing = job(body("ast_doesnotexist"))
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "TRYON_INPUT_NOT_FOUND", missing.text
    foreign = upload_picture((1, 2, 3), ws="wb", who="b")
    other_ws = job(body(foreign))
    assert other_ws.status_code == 404, "another workspace's picture does not exist here"
    assert job({**body(person), "edit": {"kind": "pattern", "value": {"image": 7}}}).status_code == 422
