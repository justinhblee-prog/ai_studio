"""`tools/local_qwen/local_qwen_service.py` opt-in try-on shaping: `fit_hint` (cropped waist, tops only) and free-text `extra`.

The Qwen engine pulls a cardigan / top down over the whole short skirt on a short-skirt model (cg16).  The sentence that fixed it on the GPU
(B, cropped_waist) is offered only when the caller asks for it: form field ``fit_hint=cropped_waist`` with ``category=tops``.  An optional
free-text form field ``extra`` is appended too (trimmed to 240 chars).

Hard regression boundary (PR #301, 07436ed528): a request without ``fit_hint`` / ``extra`` (the site's checkbox is unchecked by default) must
build exactly the PR #301 prompt, job options and restore call.  The sleeve reach (nk=151) and the tops prompt stay untouched.

The service runs on the GPU PC and its worker imports OpenCV / the FASHN parser lazily, so the module is loaded with a stub for `requests`
when missing and the worker step is driven with a fake `_comfy` / `_restore` that record what they were handed.
"""
from __future__ import annotations

import importlib.util
import inspect
import io
import queue
import sys
import types
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image
from starlette.datastructures import UploadFile

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "tools" / "local_qwen" / "local_qwen_service.py"
SITE = ROOT / "site"

CROP_SENTENCE = ("Wear the top cropped neatly at the waist above the lower garment so the entire skirt or bottom remains fully visible "
                 "and unchanged.")

# The PR #301 job options for a default site request (up=2048 is what site/ko|en/tryon-studio.html sends).
PR301_OPTS = {"steps": "", "seed": "", "restore": "", "color": "", "color_target": "", "color_names": "", "color_items": "", "slots": "",
              "props": "", "bg_color": "", "sr": "", "mood": "", "desc": "", "up": "2048"}
# Every form field of create_job as plain strings (calling the endpoint function directly does not run FastAPI's Form defaults).
FORM = {"steps": "", "guidance": "", "segfree": "", "gtype": "", "noprep": "", "seed": "", "restore": "", "sr": "", "color": "",
        "color_target": "", "color_names": "", "color_items": "", "slots": "", "props": "", "mood": "", "desc": "", "up": "2048",
        "bg_color": "", "fit_hint": "", "extra": ""}


@pytest.fixture(scope="module")
def service():
    saved = sys.modules.get("requests")
    if saved is None:
        sys.modules["requests"] = types.ModuleType("requests")   # only used inside _comfy() at run time
    spec = importlib.util.spec_from_file_location("local_qwen_service_fit_hint_under_test", SERVICE)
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
    """Call create_job() the way the site's /__tryon/new multipart request reaches it and return the queued job."""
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
    """Drive one job through the service's worker loop with fake model + restore steps; returns what each was handed."""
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
    return seen, model_answer


def test_form_fields_exist_and_default_to_empty(service):
    params = inspect.signature(service.create_job).parameters
    for name in ("fit_hint", "extra"):
        assert name in params, f"create_job must accept the optional form field {name}"
        assert params[name].default.default == "", f"{name} must default to an empty string"


def test_default_request_is_the_pr301_prompt_options_and_restore(service, monkeypatch):
    """fit_hint="" and extra="" (checkbox off): identical prompt, identical job options, identical restore call to PR #301."""
    job = _create(service)
    assert job[4] == PR301_OPTS, "default job options must not gain fit_hint / extra keys"

    seen, model_answer = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["category"] == "tops"
    assert seen["comfy"]["extra"] == "", "nothing may be appended to the PR #301 tops prompt"
    assert seen["prompt"] == service.PROMPTS["tops"] == service.q.PROMPT
    assert seen["restore"] == {"category": "tops", "slots": "", "props": "", "sr_on": True, "result": model_answer}


def test_cropped_waist_hint_appends_the_verified_sentence_on_tops(service, monkeypatch):
    job = _create(service, fit_hint="cropped_waist")
    assert job[4] == {**PR301_OPTS, "fit_hint": "cropped_waist"}

    seen, model_answer = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["extra"] == " " + CROP_SENTENCE
    assert seen["prompt"] == service.PROMPTS["tops"] + " " + CROP_SENTENCE
    assert seen["prompt"].startswith(service.q.PROMPT), "the PR #301 tops prompt stays the base, the hint only follows it"
    assert seen["prompt"].endswith(CROP_SENTENCE)
    # the restore step is not shaped by the hint: same call as the default request
    assert seen["restore"] == {"category": "tops", "slots": "", "props": "", "sr_on": True, "result": model_answer}


def test_cropped_waist_hint_is_tops_only(service, monkeypatch):
    job = _create(service, category="bottoms", fit_hint="cropped_waist")
    seen, _ = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["category"] == "bottoms"
    assert seen["comfy"]["extra"] == ""
    assert seen["prompt"] == service.PROMPTS["bottoms"]
    assert CROP_SENTENCE not in seen["prompt"]


def test_extra_is_trimmed_to_240_chars_and_appended(service, monkeypatch):
    trimmed = "x" * service.MAX_EXTRA_CHARS
    job = _create(service, extra="  " + trimmed + "OVERFLOW  ")
    assert service.MAX_EXTRA_CHARS == 240
    assert job[4] == {**PR301_OPTS, "extra": trimmed}

    seen, _ = _run_worker(service, monkeypatch, job)
    assert seen["comfy"]["extra"] == " " + trimmed
    assert seen["prompt"] == service.PROMPTS["tops"] + " " + trimmed
    assert "OVERFLOW" not in seen["prompt"]


def test_fit_hint_and_extra_together_keep_both_after_the_base_prompt(service, monkeypatch):
    job = _create(service, fit_hint="cropped_waist", extra="keep the gold buttons")
    seen, _ = _run_worker(service, monkeypatch, job)
    assert seen["prompt"] == service.PROMPTS["tops"] + " " + CROP_SENTENCE + " keep the gold buttons"


def test_blank_extra_is_not_a_job_option(service, monkeypatch):
    job = _create(service, extra="   \n ")
    assert job[4] == PR301_OPTS
    seen, _ = _run_worker(service, monkeypatch, job)
    assert seen["prompt"] == service.PROMPTS["tops"]


def test_unknown_fit_hint_is_refused(service):
    with pytest.raises(HTTPException) as caught:
        _create(service, fit_hint="crop_everything")
    assert caught.value.status_code == 422
    _drain(service)


def test_the_sleeve_reach_and_tops_prompt_stay_pr301(service):
    text = SERVICE.read_text(encoding="utf-8")
    assert 'nk = 301 if category == "pose" else (151 if category in ("hat", "bag", "hair", "tops", "one-pieces", "outfit") else 61)' in text
    assert '"tops": q.PROMPT' in text, "the tops prompt stays the PR #301 one"
    assert 'Keep the person\'s current bottoms' not in text, "the PR #296 bottoms prompt must not come back"
    assert list(inspect.signature(service._restore).parameters) == ["person", "result", "category", "slots", "props", "sr_on"]


@pytest.mark.parametrize("lang, label", [
    ("ko", "크롭 기장 · 하의 유지 (짧은 치마 추천)"),
    ("en", "Crop at waist · keep bottom visible (recommended for short skirts)"),
])
def test_site_checkbox_is_unchecked_by_default_and_only_then_sends_fit_hint(lang, label):
    html = (SITE / lang / "tryon-studio.html").read_text(encoding="utf-8")
    assert f'<input type="checkbox" id="cropfit"> <span>{label}</span>' in html, "one unchecked checkbox line next to the #go button"
    assert html.count("fit_hint") == 2, "fit_hint is sent from exactly two places: colorTryon (FormData) and liveTryon (JSON)"
    assert ("if(document.getElementById('cropfit')&&document.getElementById('cropfit').checked)"
            "fd.append('fit_hint','cropped_waist')") in html, "colorTryon: fit_hint is appended only while the checkbox is checked"
    assert ("if(document.getElementById('cropfit')&&document.getElementById('cropfit').checked)"
            "jb.fit_hint='cropped_waist'") in html, "liveTryon: fit_hint is added to the JSON body only while the checkbox is checked"
