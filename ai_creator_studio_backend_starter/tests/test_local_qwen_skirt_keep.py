"""`tools/local_qwen/local_qwen_service.py` restore step: a short skirt stays from the photo when a top is tried on.

The PC engine (Qwen-Image-Edit) pulls a cardigan / top down over the whole skirt on a short-skirt model (cg16: the charcoal pleated skirt
disappeared and the cardigan read as a mini dress).  The guard is restore-side only: when the person wears a SHORT skirt and the category is
`tops`, the lower part of that skirt is kept from the photo, so the new top ends at the skirt's waistband.

Hard regression boundary (PR #301, cg11 mustang + jeans): a person with pants / jeans carries no skirt label, the guard never fires and the
restore takes exactly the PR #301 path.  The sleeve fix (nk=151) and the prompts stay untouched.

The service runs on the operator's GPU PC with OpenCV and the FASHN parser; neither is guaranteed in CI.  These tests load the module from its
file with a fake parser and a small numpy stand-in for the handful of cv2 calls the `tops` path makes (dilate, GaussianBlur, ...), so the
mask arithmetic is exercised for real on both sides of the guard.
"""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

SERVICE = Path(__file__).resolve().parents[2] / "tools" / "local_qwen" / "local_qwen_service.py"

LABELS_TO_IDS = {"background": 0, "face": 1, "hair": 2, "top": 3, "dress": 4, "skirt": 5, "pants": 6, "belt": 7, "bag": 8,
                 "hat": 9, "scarf": 10, "glasses": 11, "arms": 12, "hands": 13, "legs": 14, "feet": 15, "torso": 16, "jewelry": 17}
BODY_COVERAGE_TO_LABELS = {"upper_body": ["top", "dress", "scarf"], "lower_body": ["skirt", "pants", "belt"],
                           "full_body": ["top", "dress", "scarf", "skirt", "pants", "belt"]}
CATEGORY_TO_BODY_COVERAGE = {"tops": "upper_body", "bottoms": "lower_body", "one-pieces": "full_body"}

PHOTO_BG = (240, 240, 245)
PHOTO_SKIN = (222, 186, 166)
PHOTO_FACE = (214, 170, 150)
PHOTO_TOP = (200, 200, 205)
PHOTO_SKIRT = (58, 62, 70)
PHOTO_JEANS = (60, 90, 150)
MODEL_BG = (255, 0, 255)
MODEL_GARMENT = (12, 190, 60)

W, H = 96, 160
HEAD = (slice(10, 34), slice(36, 60))
HAIR = (slice(3, 10), slice(34, 62))
TORSO = (slice(50, 100), slice(28, 68))         # the person's own top
SKIRT = (slice(100, 139), slice(30, 66))        # a short skirt: 39 px of a 153 px body = 0.25
LEGS = (slice(139, 156), slice(30, 66))
JEANS = (slice(100, 156), slice(30, 66))


def _fake_cv2():
    """Only the cv2 calls the `tops` restore path makes, in numpy."""
    fake = types.ModuleType("cv2")
    fake.INTER_NEAREST = 0

    def _dilate(img, kernel):
        a = np.asarray(img)
        kh, kw = kernel.shape
        ph, pw = kh // 2, kw // 2
        pad = np.pad(a, ((0, 0), (pw, pw)), mode="constant", constant_values=0)
        win = np.lib.stride_tricks.sliding_window_view(pad, kw, axis=1)
        a = win.max(axis=-1)
        pad = np.pad(a, ((ph, ph), (0, 0)), mode="constant", constant_values=0)
        win = np.lib.stride_tricks.sliding_window_view(pad, kh, axis=0)
        return win.max(axis=-1).astype(np.asarray(img).dtype)

    def _gauss(img, ksize=(0, 0), sigma=1.5):
        a = np.asarray(img, dtype=np.float32)
        r = max(1, int(round(4 * sigma)))
        x = np.arange(-r, r + 1, dtype=np.float32)
        k = np.exp(-(x * x) / (2 * sigma * sigma))
        k /= k.sum()
        for axis in (0, 1):
            pad = [(0, 0)] * a.ndim
            pad[axis] = (r, r)
            ap = np.pad(a, pad, mode="edge")
            win = np.lib.stride_tricks.sliding_window_view(ap, 2 * r + 1, axis=axis)
            a = np.tensordot(win, k, axes=([-1], [0]))
        return a

    def _resize(a, dsize, interpolation=None):   # nearest, dsize = (w, h)
        w, h = dsize
        ih, iw = a.shape[:2]
        return a[(np.arange(h) * ih // h)][:, (np.arange(w) * iw // w)]

    fake.dilate = _dilate
    fake.GaussianBlur = _gauss
    fake.resize = _resize
    fake.medianBlur = lambda a, k: np.asarray(a)   # flat background median: the photo's own pixels
    fake.morphologyEx = lambda *a, **k: a[0]
    fake.connectedComponents = lambda a: (1, np.zeros(np.asarray(a).shape, dtype=np.int32))
    fake.erode = lambda a, kernel: a
    return fake


@pytest.fixture(scope="module")
def service():
    saved = {n: sys.modules.get(n) for n in ("requests",)}
    if "requests" not in sys.modules:
        sys.modules["requests"] = types.ModuleType("requests")
    spec = importlib.util.spec_from_file_location("local_qwen_service_under_test", SERVICE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    for n, m in saved.items():
        if m is None:
            sys.modules.pop(n, None)
        else:
            sys.modules[n] = m
    return module


@pytest.fixture()
def parser(monkeypatch, service):
    """A human parser drawn by the test: the person photo and the model answer get their own label maps."""
    fake = types.ModuleType("fashn_human_parser")
    fake.LABELS_TO_IDS = dict(LABELS_TO_IDS)
    fake.BODY_COVERAGE_TO_LABELS = BODY_COVERAGE_TO_LABELS
    fake.CATEGORY_TO_BODY_COVERAGE = CATEGORY_TO_BODY_COVERAGE
    state = {"person": None, "result": None}

    class _HumanParser:
        def predict(self, img):
            a = np.asarray(img.convert("RGB"))
            corner = a[0, 0].astype(int)
            is_result = corner[0] > 250 and corner[1] < 10      # the model answer carries the magenta background
            return state["result"] if is_result else state["person"]

    fake.hp_model = _HumanParser()
    monkeypatch.setitem(sys.modules, "fashn_human_parser", fake)
    monkeypatch.setitem(sys.modules, "cv2", _fake_cv2())
    monkeypatch.setattr(service, "_hp", fake.hp_model)
    return state


def _blank(color):
    return np.full((H, W, 3), color, dtype=np.uint8)


def person_photo(skirt: bool) -> Image.Image:
    a = _blank(PHOTO_BG)
    a[HEAD] = PHOTO_FACE
    a[HAIR] = PHOTO_SKIN
    a[TORSO] = PHOTO_TOP
    if skirt:
        a[SKIRT] = PHOTO_SKIRT
        a[LEGS] = PHOTO_SKIN
    else:
        a[JEANS] = PHOTO_JEANS
    return Image.fromarray(a)


def person_labels(skirt: bool) -> np.ndarray:
    seg = np.zeros((H, W), dtype=np.int32)
    seg[HEAD] = LABELS_TO_IDS["face"]
    seg[HAIR] = LABELS_TO_IDS["hair"]
    seg[TORSO] = LABELS_TO_IDS["top"]
    if skirt:
        seg[SKIRT] = LABELS_TO_IDS["skirt"]
        seg[LEGS] = LABELS_TO_IDS["legs"]
    else:
        seg[JEANS] = LABELS_TO_IDS["pants"]
    return seg


def model_answer(skirt: bool, cover_to_thigh: bool = True) -> Image.Image:
    """What Qwen hands back: a black cardigan painted over the top; on the skirt model it is drawn down to the skirt hem as a mini dress."""
    a = _blank(MODEL_BG)
    a[HEAD] = PHOTO_FACE
    a[HAIR] = (90, 60, 40)
    a[TORSO] = MODEL_GARMENT
    if cover_to_thigh:
        a[SKIRT if skirt else JEANS] = MODEL_GARMENT
    else:
        a[SKIRT if skirt else JEANS] = PHOTO_SKIRT if skirt else PHOTO_JEANS
    if skirt:
        a[LEGS] = PHOTO_SKIN
    return Image.fromarray(a)


def model_labels(skirt: bool, cover_to_thigh: bool = True) -> np.ndarray:
    seg = np.zeros((H, W), dtype=np.int32)
    seg[HEAD] = LABELS_TO_IDS["face"]
    seg[HAIR] = LABELS_TO_IDS["hair"]
    seg[TORSO] = LABELS_TO_IDS["top"]
    if cover_to_thigh:
        seg[SKIRT if skirt else JEANS] = LABELS_TO_IDS["top"]     # the parser takes the long cardigan for a top
    else:
        seg[SKIRT if skirt else JEANS] = LABELS_TO_IDS["skirt" if skirt else "pants"]
    if skirt:
        seg[LEGS] = LABELS_TO_IDS["legs"]
    return seg


def rgb(img) -> np.ndarray:
    return np.asarray(img.convert("RGB"))


def test_a_pants_model_never_enters_the_skirt_guard(service, parser):
    """cg11 (jeans): no skirt label -> the guard returns nothing and the restore is the PR #301 code path, pixel for pixel."""
    seg = person_labels(skirt=False)
    assert service._skirt_keep_region(seg, W, H, LABELS_TO_IDS["skirt"]) is None

    parser["person"] = seg
    parser["result"] = model_labels(skirt=False)
    out = rgb(service._restore(person_photo(False), model_answer(False), "tops"))

    called = []
    real = service._skirt_keep_region

    def spy(*a, **k):
        r = real(*a, **k)
        called.append(r)
        return r

    service._skirt_keep_region = spy
    try:
        out_again = rgb(service._restore(person_photo(False), model_answer(False), "tops"))
    finally:
        service._skirt_keep_region = real

    assert len(called) == 1 and called[0] is None, "the tops path must ask the guard and get None on pants"
    assert np.array_equal(out, out_again), "with no short skirt the restore must be exactly what it was before the guard"
    assert (out[62:90, 36:62] == np.array(MODEL_GARMENT, dtype=np.uint8)).all(), "the new top still comes from the model"
    assert (out[112:150, 38:60] == np.array(MODEL_GARMENT, dtype=np.uint8)).all(), "the (broken) model answer is untouched: no guard on pants"


def test_a_short_skirt_under_a_top_stays_from_the_photo(service, parser):
    """cg16: the cardigan was drawn down over the whole skirt. The lower skirt must come back from the photo, the waistband part may stay the top."""
    parser["person"] = person_labels(skirt=True)
    parser["result"] = model_labels(skirt=True)
    out = rgb(service._restore(person_photo(True), model_answer(True), "tops"))

    # the skirt below the overlap band is the photo's own charcoal skirt, not the model's cardigan
    assert (out[112:134, 38:58] == np.array(PHOTO_SKIRT, dtype=np.uint8)).all(), "the skirt was drawn over by the top"
    # the very top of the skirt (waistband) may still be covered by the new top
    assert (out[100:102, 40:56] == np.array(MODEL_GARMENT, dtype=np.uint8)).all(), "the waistband overlap band must stay the new top"
    # above the skirt the new top is still the model's
    assert (out[60:90, 34:62] == np.array(MODEL_GARMENT, dtype=np.uint8)).all()
    # legs below the skirt stay the photo's
    assert (out[LEGS] == np.array(PHOTO_SKIN, dtype=np.uint8)).all()


def test_without_the_guard_the_same_input_loses_the_skirt(service, parser, monkeypatch):
    """Control: the guard is what makes the difference on the skirt model."""
    parser["person"] = person_labels(skirt=True)
    parser["result"] = model_labels(skirt=True)
    monkeypatch.setattr(service, "_skirt_keep_region", lambda *a, **k: None)
    out = rgb(service._restore(person_photo(True), model_answer(True), "tops"))
    assert (out[112:134, 38:58] == np.array(MODEL_GARMENT, dtype=np.uint8)).all()


def test_the_guard_keeps_only_a_short_skirt(service):
    long_seg = person_labels(skirt=True).copy()
    long_seg[100:156, 30:66] = LABELS_TO_IDS["skirt"]          # a long skirt down to the ankles (56 px of a 153 px body)
    assert service._skirt_keep_region(long_seg, W, H, LABELS_TO_IDS["skirt"]) is None

    noise = person_labels(skirt=False).copy()
    noise[120:123, 40:46] = LABELS_TO_IDS["skirt"]             # a 18 px parser speck on jeans
    assert service._skirt_keep_region(noise, W, H, LABELS_TO_IDS["skirt"]) is None


def test_a_top_that_already_ends_above_the_skirt_is_kept_as_drawn(service, parser):
    parser["person"] = person_labels(skirt=True)
    parser["result"] = model_labels(skirt=True, cover_to_thigh=False)
    out = rgb(service._restore(person_photo(True), model_answer(True, cover_to_thigh=False), "tops"))
    assert (out[112:134, 38:58] == np.array(PHOTO_SKIRT, dtype=np.uint8)).all()
    assert (out[62:90, 36:62] == np.array(MODEL_GARMENT, dtype=np.uint8)).all()


def test_the_sleeve_reach_stays_151(service):
    """The PR #296/#301 sleeve fix on the tops path is not touched by the skirt guard."""
    text = SERVICE.read_text(encoding="utf-8")
    assert 'nk = 301 if category == "pose" else (151 if category in ("hat", "bag", "hair", "tops", "one-pieces", "outfit") else 61)' in text
    assert '"tops": q.PROMPT' in text, "the tops prompt stays the PR #301 one"
    src = Path(SERVICE).read_text(encoding="utf-8")
    assert 'Keep the person\'s current bottoms' not in src, "the PR #296 prompt that drew a brown long skirt on cg11 must not come back"


def test_the_sleeve_taken_beyond_the_silhouette_is_admitted_on_tops(service, parser):
    """A sleeve drawn 45 px outside the person silhouette is inside the 151 px reach but outside the old 61 px one."""
    w, h = 240, 320
    a = np.full((h, w, 3), PHOTO_BG, dtype=np.uint8)
    a[:] = PHOTO_BG
    a[40:80, 100:140] = PHOTO_FACE
    a[100:230, 95:145] = PHOTO_TOP
    p = Image.fromarray(a)
    r = np.full((h, w, 3), MODEL_BG, dtype=np.uint8)
    r[40:80, 100:140] = PHOTO_FACE
    r[100:230, 95:145] = MODEL_GARMENT
    r[110:200, 180:205] = MODEL_GARMENT          # the puffed sleeve reaching 35 px beyond the silhouette
    seg_p = np.zeros((h, w), dtype=np.int32)
    seg_p[40:80, 100:140] = LABELS_TO_IDS["face"]
    seg_p[100:230, 95:145] = LABELS_TO_IDS["top"]
    seg_r = seg_p.copy()
    seg_r[110:200, 180:205] = LABELS_TO_IDS["top"]
    parser["person"] = seg_p
    parser["result"] = seg_r

    out = rgb(service._restore(p, Image.fromarray(r), "tops"))
    assert (out[116:194, 186:200] == np.array(MODEL_GARMENT, dtype=np.uint8)).all(), "the wide sleeve is inside the 151 px tops reach"
