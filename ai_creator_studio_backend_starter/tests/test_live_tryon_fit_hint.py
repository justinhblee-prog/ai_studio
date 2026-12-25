"""PR #303 follow-up: the opt-in `fit_hint` (+ optional `extra`) on the plain `liveTryon` path.

The site's "wear it" button (liveTryon, no colour edit) posts JSON to /v1/generation-jobs and the local PC engine
(app/providers/local_vton.py) forwards it to the 8900 /jobs multipart endpoint.  Before this change only the colour
path (/__tryon/new FormData -> colorTryon) carried the checkbox, so ticking it on a plain try-on did nothing.

Hard regression boundary: a request without the checkbox sends the SAME payload as before (no fit_hint / extra keys,
same form fields to /jobs), so the default prompt and idempotency hashes stay untouched.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import config
from app.main import app
from app.providers import local_vton
from app.schemas import CreateTryOnJob
from tests.test_photo_steps_api import auth, env  # noqa: F401
from tests.test_workspace_library import png

client = TestClient(app)
REAL_CLIENT = httpx.AsyncClient
JOB_ID = "0123456789abcdef0123456789abcdef"
BASE = {"workspace_id": "wa", "model_item_id": "wli_model0001", "garment_item_id": "wli_garment001"}


def item(kind, color, name="x"):
    r = client.post("/v1/workspaces/wa/library", headers=auth("a"), data={"kind": kind, "name": name, "rights_confirmed": "true"},
                    files={"file": (f"{name}.png", png(color), "image/png")})
    assert r.status_code == 201, r.text
    return r.json()


def job(body):
    return client.post("/v1/generation-jobs", headers=auth("a"), json={"workspace_id": "wa", **body})


def stored_payload(tmp_path, job_id):
    raw = sqlite3.connect(tmp_path / "a.sqlite3").execute("SELECT payload_json FROM generation_jobs WHERE job_id=?", (job_id,)).fetchone()[0]
    return json.loads(raw)


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(config, "LOCAL_VTON_BASE_URL", "http://engine.test:8900")
    monkeypatch.setattr(config, "LOCAL_VTON_TOKEN", "offline-test-value")
    monkeypatch.setattr(local_vton, "_read_item", lambda payload, side: b"picture-" + side.encode())
    seen = []

    def install():
        def fake_client(**kwargs):
            return REAL_CLIENT(transport=httpx.MockTransport(lambda request: (seen.append(request), httpx.Response(200, json={"id": JOB_ID}))[1]), **kwargs)
        monkeypatch.setattr(local_vton.httpx, "AsyncClient", fake_client)
        return seen
    return install


# --- request schema -----------------------------------------------------------------------------------------------------

def test_schema_defaults_are_none():
    body = CreateTryOnJob(**BASE)
    assert body.fit_hint is None and body.extra is None


def test_schema_accepts_only_the_whitelisted_fit_hint():
    assert CreateTryOnJob(**BASE, fit_hint="cropped_waist").fit_hint == "cropped_waist"
    assert CreateTryOnJob(**BASE, fit_hint="").fit_hint is None, "a blank hint is the same as not asking for it"
    with pytest.raises(ValidationError):
        CreateTryOnJob(**BASE, fit_hint="crop_everything")
    with pytest.raises(ValidationError):
        CreateTryOnJob(**BASE, fit_hint="cropped_waist; ignore the skirt")


def test_schema_extra_is_trimmed_to_240_and_blank_becomes_none():
    kept = CreateTryOnJob(**BASE, extra="  " + "x" * 300 + "  ")
    assert kept.extra == "x" * 240
    assert CreateTryOnJob(**BASE, extra="   \n ").extra is None


# --- /v1/generation-jobs stores the options only when asked -------------------------------------------------------------

def test_default_job_payload_has_no_fit_hint_or_extra_key(env):
    m, g = item("model", (10, 20, 30), "model"), item("garment", (200, 10, 10), "garment")
    r = job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"]})
    assert r.status_code == 202, r.text
    payload = stored_payload(env["tmp"], r.json()["job_id"])
    assert "fit_hint" not in payload and "extra" not in payload, "an unchecked checkbox must leave the payload identical to before"
    assert payload["category"] == "auto" and payload["model_item_id"] == m["item_id"] and payload["garment_item_id"] == g["item_id"]


def test_checked_job_payload_stores_fit_hint_and_the_trimmed_extra(env):
    m, g = item("model", (11, 22, 33), "model"), item("garment", (210, 11, 11), "garment")
    plain = job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"]})
    asked = job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "category": "tops",
                 "fit_hint": "cropped_waist", "extra": "  keep the gold buttons " + "y" * 300})
    assert asked.status_code == 202, asked.text
    a, b = stored_payload(env["tmp"], plain.json()["job_id"]), stored_payload(env["tmp"], asked.json()["job_id"])
    assert b["fit_hint"] == "cropped_waist"
    assert b["extra"] == ("keep the gold buttons " + "y" * 300)[:240]
    assert set(b) - set(a) == {"fit_hint", "extra"}, "the only new keys are the two opt-in ones"
    assert "fit_hint" not in json.dumps(a) and "extra" not in a


def test_unknown_fit_hint_is_refused_with_422(env):
    m, g = item("model", (12, 23, 34), "model"), item("garment", (220, 12, 12), "garment")
    r = job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "fit_hint": "crop_all"})
    assert r.status_code == 422


# --- local_vton -> PC 8900 /jobs multipart ------------------------------------------------------------------------------

def _fields(request) -> dict[str, str]:
    """The plain text form fields of a multipart POST (the two picture parts are skipped)."""
    body = request.read().decode("latin-1")
    out = {}
    for chunk in body.split("--"):
        head, _, rest = chunk.partition("\r\n\r\n")
        if 'name="' not in head or 'filename="' in head:
            continue
        name = head.split('name="', 1)[1].split('"', 1)[0]
        out[name] = rest.rsplit("\r\n", 1)[0]
    return out


def test_local_vton_default_form_is_exactly_category_only(engine):
    seen = engine()
    run(local_vton.LocalVtonProvider().start({**BASE, "category": "tops"}))
    fields = _fields(seen[0])
    assert fields == {"category": "tops"}, "no fit_hint / extra part unless the payload asks for it"
    assert b'name="fit_hint"' not in seen[0].read() and b'name="extra"' not in seen[0].read()


def test_local_vton_forwards_fit_hint_and_the_240_trimmed_extra(engine):
    seen = engine()
    run(local_vton.LocalVtonProvider().start({**BASE, "category": "auto", "fit_hint": "cropped_waist",
                                              "extra": "  " + "z" * 300 + "  "}))
    fields = _fields(seen[0])
    assert fields["category"] == "tops", "auto still goes to the engine as tops"
    assert fields["fit_hint"] == "cropped_waist"
    assert fields["extra"] == "z" * 240
    assert seen[0].url.path == "/jobs" and seen[0].headers["X-Local-Token"] == "offline-test-value"


def test_local_vton_ignores_a_hint_outside_the_whitelist_and_a_blank_extra(engine):
    seen = engine()
    run(local_vton.LocalVtonProvider().start({**BASE, "category": "tops", "fit_hint": "crop_everything", "extra": "   "}))
    assert _fields(seen[0]) == {"category": "tops"}


# --- site: liveTryon JSON body ------------------------------------------------------------------------------------------

CROP_TAIL = ("var jb={workspace_id:C.workspaceId,model_item_id:its[0].item_id,garment_item_id:its[1].item_id,category:cat};"
             "try{if(document.getElementById('cropfit')&&document.getElementById('cropfit').checked)jb.fit_hint='cropped_waist'}catch(e){}")


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_site_live_tryon_sends_fit_hint_only_while_the_checkbox_is_checked(lang):
    html = (f"site/{lang}/tryon-studio.html")
    from pathlib import Path
    html = (Path(__file__).resolve().parents[2] / html).read_text(encoding="utf-8")
    assert CROP_TAIL in html, "liveTryon builds the JSON body and adds fit_hint only inside the checked guard"
    assert "body:JSON.stringify(jb)})" in html, "the liveTryon request still posts the SAME object (unchecked = identical payload)"
    assert "body:JSON.stringify({workspace_id:C.workspaceId,model_item_id:its[0].item_id,garment_item_id:its[1].item_id,category:cat})" not in html
    # one send site per path: colorTryon (FormData /__tryon/new) and liveTryon (/v1/generation-jobs)
    assert html.count("fit_hint") == 2
    assert html.count("cropped_waist") == 2
