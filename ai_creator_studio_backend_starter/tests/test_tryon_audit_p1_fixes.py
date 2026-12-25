"""PR #305: the five P1 try-on bugs from the tryon-studio full audit (work_pr303/AUDIT_tryon-studio.md), as regression tests.

1. Pattern / fabric edit (the site's "change garment" tab) reached neither engine path: the local engine has no pattern/fabric compositing
   and local_vton refuses ``edit``, so the edit text (``AIS_EDIT_TEXT``) is now sent as the engine's ``extra`` prompt addition from both
   the /__tryon/new FormData (colorTryon) and the /v1/generation-jobs JSON body (liveTryon), instead of being dropped silently.
2. The "make another version" seed only reached /__tryon/new FormData; liveTryon now adds ``seed`` to the JSON body and local_vton
   forwards it to the PC engine's /jobs ``seed`` field. Without a re-roll the payload carries no ``seed`` key and the engine default
   (VTON_SEED, 42) is unchanged.
3. ``reuse`` left the old model pick in place (a garment change then overwrote the result-as-model) and set fromLib=false, which hit the
   hidden usage-rights checkbox gate. The pick is cleared, ``reuseModel`` remembers the result is the model, and #go accepts it.
4. en/studio-3d.html now has the ais_pending_3d hand-off of ko/studio-3d.html (with English copy).
5. OUTFIT_ASPECT no longer flips a wide single garment photo (aspect > 1.5) into "outfit" (which dropped the tops prompt, fit_hint and
   the single-garment restore). Only category="outfit" (explicit) or a multi-slot outfit sheet is treated as an outfit.
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import queue
import sqlite3
import sys
import types
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from app import config
from app.main import app
from app.providers import fashn, local_vton
from app.schemas import CreateTryOnJob
from tests.test_photo_steps_api import auth, env  # noqa: F401
from tests.test_workspace_library import png

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "tools" / "local_qwen" / "local_qwen_service.py"
SITE = ROOT / "site"
CROP_SENTENCE = ("Wear the top cropped neatly at the waist above the lower garment so the entire skirt or bottom remains fully visible "
                 "and unchanged.")
JOB_ID = "0123456789abcdef0123456789abcdef"
BASE = {"workspace_id": "wa", "model_item_id": "wli_model0001", "garment_item_id": "wli_garment001"}

client = TestClient(app)
REAL_CLIENT = httpx.AsyncClient

# The PR #301 job options for a default site request (up=2048 is what site/ko|en/tryon-studio.html sends).
PR301_OPTS = {"steps": "", "seed": "", "restore": "", "color": "", "color_target": "", "color_names": "", "color_items": "", "slots": "",
              "props": "", "bg_color": "", "sr": "", "mood": "", "desc": "", "up": "2048"}
FORM = {"steps": "", "guidance": "", "segfree": "", "gtype": "", "noprep": "", "seed": "", "restore": "", "sr": "", "color": "",
        "color_target": "", "color_names": "", "color_items": "", "slots": "", "props": "", "mood": "", "desc": "", "up": "2048",
        "bg_color": "", "fit_hint": "", "extra": ""}


# --- engine (tools/local_qwen/local_qwen_service.py) -----------------------------------------------------------------------

@pytest.fixture(scope="module")
def service():
    saved = sys.modules.get("requests")
    if saved is None:
        sys.modules["requests"] = types.ModuleType("requests")   # only used inside _comfy() at run time
    spec = importlib.util.spec_from_file_location("local_qwen_service_p1_under_test", SERVICE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        if saved is None:
            sys.modules.pop("requests", None)
    return module


def _upload(data: bytes, name: str = "p.png") -> UploadFile:
    return UploadFile(file=io.BytesIO(data), filename=name)


def _png(w: int = 64, h: int = 64, color=(120, 130, 140)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


def _drain(service) -> None:
    while True:
        try:
            service._queue.get_nowait()
        except queue.Empty:
            return


def _create(service, category: str = "tops", garment=(64, 64), **fields):
    _drain(service)
    data = {**FORM, **fields}
    answer = service.create_job(person=_upload(_png()), garment=_upload(_png(*garment)), category=category, **data)
    job = service._queue.get_nowait()
    assert job[0] == answer["id"]
    return job


class _StopWorker(Exception):
    pass


class _OneJobQueue:
    def __init__(self, job):
        self._job = job

    def get(self):
        if self._job is None:
            raise _StopWorker()
        job, self._job = self._job, None
        return job


def _run_worker(service, monkeypatch, job):
    seen = {}
    model_answer = Image.new("RGB", job[1].size, (200, 30, 90))

    def fake_comfy(person, garment, category, seed, steps, extra=""):
        seen["comfy"] = {"category": category, "seed": seed, "steps": steps, "extra": extra}
        seen["prompt"] = service.PROMPTS[category] + extra
        return model_answer

    def fake_restore(person, result, category, slots="", props="", sr_on=False):
        seen["restore"] = {"category": category, "slots": slots, "props": props, "sr_on": sr_on, "result": result}
        return result

    monkeypatch.setattr(service, "_comfy", fake_comfy)
    monkeypatch.setattr(service, "_restore", fake_restore)
    monkeypatch.setattr(service, "_queue", _OneJobQueue(job))
    monkeypatch.setattr(service, "_jobs", {job[0]: {"status": "queued", "error": None}})
    monkeypatch.setattr(service, "_results", {})
    with pytest.raises(_StopWorker):
        service._worker()
    assert service._jobs[job[0]]["status"] == "succeeded", service._jobs[job[0]]
    assert job[0] in service._results and service._results[job[0]]
    return seen


# Bug 5: a wide single garment photo must stay a single item

def test_wide_single_tops_photo_is_not_flipped_to_outfit(service, monkeypatch):
    job = _create(service, category="tops", garment=(640, 300))   # aspect 2.13 > OUTFIT_ASPECT 1.5
    assert job[3] == "tops"
    seen = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["category"] == "tops", "a wide single garment keeps its requested category"
    assert seen["prompt"] == service.PROMPTS["tops"]
    assert seen["restore"]["category"] == "tops"


def test_wide_single_tops_photo_keeps_fit_hint_and_extra(service, monkeypatch):
    """The old aspect flip ignored fit_hint (it is applied to category tops only) - now the hint reaches the prompt."""
    job = _create(service, category="tops", garment=(640, 300), fit_hint="cropped_waist", extra="garment pattern: stripe #5e6ad2")
    seen = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["category"] == "tops"
    assert seen["prompt"] == service.PROMPTS["tops"] + " " + CROP_SENTENCE + " garment pattern: stripe #5e6ad2"
    assert seen["restore"]["category"] == "tops"


def test_explicit_outfit_category_is_kept_for_any_aspect(service, monkeypatch):
    job = _create(service, category="outfit", garment=(300, 640))
    assert job[3] == "outfit"
    seen = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["category"] == "outfit"
    assert seen["prompt"] == service.PROMPTS["outfit"]
    assert seen["restore"]["category"] == "outfit"


def test_multi_slot_wide_sheet_is_outfit(service, monkeypatch):
    job = _create(service, category="tops", garment=(1024, 512), slots="top,bottom")
    seen = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["category"] == "outfit"


def test_single_slot_wide_photo_stays_single(service, monkeypatch):
    job = _create(service, category="tops", garment=(1024, 512), slots="top")
    seen = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["category"] == "tops", "one garment slot is never an outfit sheet"


def test_narrow_photo_with_two_slots_is_not_outfit(service, monkeypatch):
    """Several slots but not the wide sheet shape (e.g. a portrait single picture): keep the requested category."""
    job = _create(service, category="tops", garment=(300, 640), slots="top,bottom")
    seen = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["category"] == "tops"


def test_outfit_is_a_category_accepted_by_the_engine_endpoint(service):
    assert "outfit" in service.CATEGORIES
    job = _create(service, category="outfit", garment=(1024, 512))
    assert job[3] == "outfit" and job[4] == PR301_OPTS


def test_extra_edit_text_is_appended_for_a_non_tops_category_too(service, monkeypatch):
    """Pattern / fabric text is forwarded as `extra`; the engine appends it for every category (not only tops)."""
    job = _create(service, category="one-pieces", garment=(64, 64), extra="garment fabric: denim")
    seen = _run_worker(service, monkeypatch, job)
    assert seen["prompt"] == service.PROMPTS["one-pieces"] + " garment fabric: denim"


# --- request schema / API (app/schemas.py, app/main.py) -------------------------------------------------------------------

def _item(kind, color, name="x"):
    r = client.post("/v1/workspaces/wa/library", headers=auth("a"), data={"kind": kind, "name": name, "rights_confirmed": "true"},
                    files={"file": (f"{name}.png", png(color), "image/png")})
    assert r.status_code == 201, r.text
    return r.json()


def _job(body):
    return client.post("/v1/generation-jobs", headers=auth("a"), json={"workspace_id": "wa", **body})


def _stored_payload(tmp_path, job_id):
    raw = sqlite3.connect(tmp_path / "a.sqlite3").execute("SELECT payload_json FROM generation_jobs WHERE job_id=?", (job_id,)).fetchone()[0]
    return json.loads(raw)


def test_schema_accepts_outfit_category_and_a_seed():
    body = CreateTryOnJob(**BASE, category="outfit", seed=10456)
    assert body.category == "outfit" and body.seed == 10456
    assert CreateTryOnJob(**BASE).seed is None
    assert CreateTryOnJob(**BASE, seed=0).seed == 0
    with pytest.raises(ValidationError):
        CreateTryOnJob(**BASE, seed=-1)
    with pytest.raises(ValidationError):
        CreateTryOnJob(**BASE, seed=2147483648)


def test_default_job_payload_has_no_seed_key_and_keeps_auto(env):
    m, g = _item("model", (10, 20, 30), "model"), _item("garment", (200, 10, 10), "garment")
    r = _job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"]})
    assert r.status_code == 202, r.text
    payload = _stored_payload(env["tmp"], r.json()["job_id"])
    assert "seed" not in payload, "an ordinary try-on must not carry a seed"
    assert payload["category"] == "auto"


def test_seed_and_outfit_are_stored_only_when_asked(env):
    m, g = _item("model", (11, 22, 33), "model"), _item("garment", (210, 11, 11), "garment")
    plain = _job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"]})
    asked = _job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "category": "outfit", "seed": 10456,
                  "extra": "garment pattern: check #5e6ad2"})
    assert asked.status_code == 202, asked.text
    a, b = _stored_payload(env["tmp"], plain.json()["job_id"]), _stored_payload(env["tmp"], asked.json()["job_id"])
    assert b["seed"] == 10456 and b["category"] == "outfit"
    assert b["extra"] == "garment pattern: check #5e6ad2"
    assert a["category"] == "auto" and "seed" not in a and "extra" not in a
    assert set(b) - set(a) == {"seed", "extra"}


def test_out_of_range_seed_is_refused_with_422(env):
    m, g = _item("model", (12, 23, 34), "model"), _item("garment", (220, 12, 12), "garment")
    r = _job({"model_item_id": m["item_id"], "garment_item_id": g["item_id"], "seed": -5})
    assert r.status_code == 422


# --- local_vton -> PC 8900 /jobs multipart ------------------------------------------------------------------------------

@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(config, "LOCAL_VTON_BASE_URL", "http://engine.test:8900")
    monkeypatch.setattr(config, "LOCAL_VTON_TOKEN", "offline-test-value")
    monkeypatch.setattr(local_vton, "_read_item", lambda payload, side: b"picture-" + side.encode())
    seen = []

    def install():
        def fake_client(**kwargs):
            return REAL_CLIENT(transport=httpx.MockTransport(lambda request: (seen.append(request),
                                                                               httpx.Response(200, json={"id": JOB_ID}))[1]), **kwargs)
        monkeypatch.setattr(local_vton.httpx, "AsyncClient", fake_client)
        return seen
    return install


def _fields(request) -> dict[str, str]:
    body = request.read().decode("latin-1")
    out = {}
    for chunk in body.split("--"):
        head, _, rest = chunk.partition("\r\n\r\n")
        if 'name="' not in head or 'filename="' in head:
            continue
        name = head.split('name="', 1)[1].split('"', 1)[0]
        out[name] = rest.rsplit("\r\n", 1)[0]
    return out


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_local_vton_forwards_seed_and_outfit_category(engine):
    seen = engine()
    _run(local_vton.LocalVtonProvider().start({**BASE, "category": "outfit", "seed": 10456}))
    fields = _fields(seen[0])
    assert fields == {"category": "outfit", "seed": "10456"}
    assert seen[0].url.path == "/jobs"


def test_local_vton_without_seed_sends_no_seed_field(engine):
    seen = engine()
    _run(local_vton.LocalVtonProvider().start({**BASE, "category": "tops"}))
    assert _fields(seen[0]) == {"category": "tops"}


def test_fashn_maps_outfit_to_auto(monkeypatch):
    monkeypatch.setattr(config, "FASHN_API_KEY", "offline-test-value")
    monkeypatch.setattr(config, "FASHN_MODEL", "tryon-v1.6")
    body = fashn.FashnProvider().build_request({"model_image_url": "https://x/m.png", "garment_image_url": "https://x/g.png",
                                               "category": "outfit"})
    assert body["inputs"]["category"] == "auto"


# --- site: ko/en tryon-studio.html and en/studio-3d.html ------------------------------------------------------------------

@pytest.mark.parametrize("lang", ["ko", "en"])
def test_site_edit_pattern_and_fabric_go_to_extra_on_both_paths(lang):
    html = (SITE / lang / "tryon-studio.html").read_text(encoding="utf-8")
    assert "try{var _et=window.AIS_EDIT_TEXT&&window.AIS_EDIT_TEXT();if(_et)fd.append('extra',_et)}catch(e){}" in html, \
        "colorTryon (/__tryon/new FormData) sends the pattern/fabric instruction as extra"
    assert "try{var _et=window.AIS_EDIT_TEXT&&window.AIS_EDIT_TEXT();if(_et)jb.extra=_et}catch(e){}" in html, \
        "liveTryon (/v1/generation-jobs JSON) sends the pattern/fabric instruction as extra"


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_site_revar_sends_the_seed_on_the_live_json_path(lang):
    html = (SITE / lang / "tryon-studio.html").read_text(encoding="utf-8")
    assert "try{if(window.__tryonSeed)jb.seed=Number(window.__tryonSeed)}catch(e){}" in html
    # the /__tryon/new FormData seed injection stays (colour path unchanged)
    assert "if(typeof u==='string'&&u.indexOf('/__tryon/new')===0&&window.__tryonSeed" in html


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_site_marks_a_multi_garment_sheet_as_outfit(lang):
    """The outfit category is sent only when the uploaded garment picture really is the multi-item canvas sheet (gSheet / rest.length>1)."""
    html = (SITE / lang / "tryon-studio.html").read_text(encoding="utf-8")
    assert "if(pn.length===1){G=pn[0];gSheet=false}else{gSheet=true;" in html
    assert "try{if(p.sheet)jb.category='outfit'}catch(e){}" in html
    assert "try{if(p.sheet)fd.set('category','outfit')}catch(e){}" in html
    assert "return liveTryon(Object.assign({},p,{sheet:gSheet}));" in html
    assert "liveTryon(Object.assign({},p,{garment:g,sheet:rest.length>1}))" in html


@pytest.mark.parametrize("lang, rights_msg", [
    ("ko", "사용 권리 확인에 체크해 주세요."),
    ("en", "Please check the usage rights box."),
])
def test_site_reuse_clears_the_model_pick_and_is_not_blocked_by_the_hidden_rights_box(lang, rights_msg):
    html = (SITE / lang / "tryon-studio.html").read_text(encoding="utf-8")
    assert "fromLib=false;reuseModel=true;try{if(LP&&LP.sel&&LP.sel.model&&LP.sel.model.length){LP.sel.model=[];if(LP.redraw)LP.redraw()}}catch(e){}" in html, \
        "reuse drops the old model pick so a garment change cannot overwrite the result-as-model"
    assert f"if(!fromLib&&!reuseModel&&!$('rights').checked)return msg('{rights_msg}');" in html, \
        "the reused AI result is not gated by the hidden rights checkbox"
    assert "if(m){reuseModel=false;useFig=false;fromLib=(m.origin!=='upload');" in html, "picking a model again restores the normal flow"
    assert "}else{if(!useFig&&!reuseModel){M=null;" in html, "applyMod keeps the reused result when no model is picked"


def test_en_studio_3d_receives_the_tryon_pending_3d_result_like_ko():
    en = (SITE / "en" / "studio-3d.html").read_text(encoding="utf-8")
    ko = (SITE / "ko" / "studio-3d.html").read_text(encoding="utf-8")
    for marker in ("function ensureEngine(w)", "function liveGen(file)", "sessionStorage.getItem('ais_pending_3d')",
                   "sessionStorage.removeItem('ais_pending_3d')", "if(!d||!window.AIS_LIVE_CONFIG||AIS.api())return;",
                   "ensureEngine('i23d')", "if(!s||!s.ok)throw {code:'ENGINE_SWITCH'};"):
        assert marker in en, f"en/studio-3d.html must have the ko hand-off marker: {marker}"
        assert marker in ko, f"ko/studio-3d.html keeps the hand-off marker: {marker}"
    assert "시착" not in en, "the English page carries English copy"
    assert "Turn" in en and "Turning the try-on result into 3D" in en
    assert "AIS_ENGINE_SWITCH=1" in en


def test_site_edit_text_wrapper_is_unchanged():
    """AIS_EDIT still rides along for cloud prompts; the local engine gets the text via extra (no edit key is posted)."""
    html = (SITE / "ko" / "tryon-studio.html").read_text(encoding="utf-8")
    assert "o=Object.assign({},o,{edit:ed})" in html
    assert "jb.edit" not in html and "fd.append('edit'" not in html
