"""`tools/local_vton_service.py` restore step: the model may never repaint the face, the hair or the photo outside the clothing.

The service itself runs on the operator's GPU PC together with the FASHN pipeline and the human parser, neither of which is installed here. The
tests load the module from its file and hand it a fake parser, so the mask arithmetic (which is plain numpy, no OpenCV) is exercised for real:
a face that the model painted over must come back exactly as it was in the photo, and a parser failure must not return the model's picture.
"""
from __future__ import annotations

import importlib.util
import sys
import time
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

SERVICE = Path(__file__).resolve().parents[2] / "tools" / "local_vton_service.py"

# The label names the FASHN human parser is expected to carry (a subset that matters here); the ids are made up.
LABELS_TO_IDS = {"background": 0, "face": 1, "hair": 2, "hat": 3, "sunglasses": 4,
                 "top": 5, "skirt": 6, "pants": 7, "dress": 8, "left-arm": 9, "right-arm": 10, "left-leg": 11, "right-leg": 12}
BODY_COVERAGE_TO_LABELS = {"upper_body": ["top"], "lower_body": ["pants", "skirt"], "full_body": ["dress"]}
CATEGORY_TO_BODY_COVERAGE = {"tops": "upper_body", "bottoms": "lower_body", "one-pieces": "full_body"}

W, H = 192, 256
HEAD = (slice(20, 70), slice(70, 122))          # rows, cols of the face in every test picture
HAIR = (slice(6, 19), slice(66, 126))
TORSO = (slice(80, 150), slice(60, 132))

PHOTO_FACE = (214, 170, 150)
PHOTO_SKIN = (222, 186, 166)
PHOTO_BG = (240, 240, 245)
MODEL_FACE = (18, 18, 18)                        # what the model draws over the face
MODEL_GARMENT = (12, 190, 60)
MODEL_BG = (255, 0, 255)


@pytest.fixture(scope="module")
def service():
    """The service module, loaded from its file (its fastapi app and job dictionary are created on import, as in the real run)."""
    spec = importlib.util.spec_from_file_location("local_vton_service_under_test", SERVICE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def parser(monkeypatch):
    """A human parser whose prediction is drawn by the test, plus the fake pipeline the module reaches through."""
    fake = types.ModuleType("fashn_human_parser")
    fake.LABELS_TO_IDS = dict(LABELS_TO_IDS)
    fake.BODY_COVERAGE_TO_LABELS = BODY_COVERAGE_TO_LABELS
    fake.CATEGORY_TO_BODY_COVERAGE = CATEGORY_TO_BODY_COVERAGE
    state = {"seg": None, "calls": 0}

    class _HumanParser:
        def predict(self, img):                      # noqa: ARG002 - the fake answers the same map for either picture
            state["calls"] += 1
            return state["seg"]

    hp = _HumanParser()
    fake.hp_model = hp
    monkeypatch.setitem(sys.modules, "fashn_human_parser", fake)
    return state


def label_map() -> np.ndarray:
    seg = np.zeros((H, W), dtype=np.int32)
    seg[HEAD] = LABELS_TO_IDS["face"]
    seg[HAIR] = LABELS_TO_IDS["hair"]
    seg[TORSO] = LABELS_TO_IDS["top"]
    return seg


def photo() -> Image.Image:
    a = np.full((H, W, 3), PHOTO_BG, dtype=np.uint8)
    a[:] = PHOTO_SKIN
    a[HEAD] = PHOTO_FACE
    return Image.fromarray(a)


def model_result() -> Image.Image:
    """What the model hands back: a different face in the same place, a garment on the torso, another background, at its own 576x768 size."""
    small = np.full((288, 216, 3), MODEL_BG, dtype=np.uint8)
    small[100:190, 70:150] = MODEL_GARMENT
    small[25:90, 80:140] = MODEL_FACE
    return Image.fromarray(small)


def as_array(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"))


def test_the_face_and_hair_keep_every_photo_pixel(service, parser):
    parser["seg"] = label_map()
    service._pipeline = types.SimpleNamespace(hp_model=sys.modules["fashn_human_parser"].hp_model)

    out = as_array(service._restore(photo(), model_result(), "tops"))
    assert out.shape == (H, W, 3)
    assert (out[HEAD] == np.array(PHOTO_FACE, dtype=np.uint8)).all(), "the model repainted the face"
    assert (out[HAIR] == np.array(PHOTO_SKIN, dtype=np.uint8)).all(), "the model repainted the hair"


def test_the_clothing_comes_from_the_model_and_the_background_stays_the_photo(service, parser):
    parser["seg"] = label_map()
    service._pipeline = types.SimpleNamespace(hp_model=sys.modules["fashn_human_parser"].hp_model)

    out = as_array(service._restore(photo(), model_result(), "tops"))
    assert (out[110:140, 80:115] == np.array(MODEL_GARMENT, dtype=np.uint8)).all(), "the garment area is not the model's"
    assert (out[200:230, 4:30] == np.array(PHOTO_SKIN, dtype=np.uint8)).all(), "the background is not the photo's"


def test_a_failed_super_resolution_does_not_stop_the_restore(service, parser, monkeypatch):
    parser["seg"] = label_map()
    service._pipeline = types.SimpleNamespace(hp_model=sys.modules["fashn_human_parser"].hp_model)

    def no_gpu(*_args, **_kwargs):
        raise RuntimeError("no CUDA device")

    monkeypatch.setattr(service, "_sr_up", no_gpu)
    out = as_array(service._restore(photo(), model_result(), "tops", sr_on=True))
    assert (out[HEAD] == np.array(PHOTO_FACE, dtype=np.uint8)).all()


def test_a_parser_without_face_labels_still_keeps_the_top_of_the_photo(service, parser, monkeypatch):
    """A parser release without face/hair labels must not mean "the model may paint the head": the clothing mask that reaches up the chin
    is answered with the photo's own top strip instead."""
    seg = label_map()
    seg[50:150, 60:132] = LABELS_TO_IDS["top"]          # the garment label creeping up over the chin
    parser["seg"] = seg
    service._pipeline = types.SimpleNamespace(hp_model=sys.modules["fashn_human_parser"].hp_model)
    fake = sys.modules["fashn_human_parser"]
    monkeypatch.setattr(fake, "LABELS_TO_IDS", {k: v for k, v in LABELS_TO_IDS.items() if k not in {"face", "hair", "hat", "sunglasses", "head"}})

    out = as_array(service._restore(photo(), model_result(), "tops"))
    top = int(round(H * service._HEAD_TOP_SHARE))
    assert (out[20:top, 70:122] == np.array(PHOTO_FACE, dtype=np.uint8)).all(), "without face labels the head must come from the photo's top strip"


def test_a_parser_failure_falls_back_to_the_geometric_restore(service, parser):
    def broken(_img):
        raise RuntimeError("parser model not loaded")

    parser["seg"] = label_map()
    service._pipeline = types.SimpleNamespace(hp_model=types.SimpleNamespace(predict=broken))

    out = as_array(service._restore_or_result(photo(), model_result(), "tops"))
    top = int(round(H * service._HEAD_TOP_SHARE))
    assert (out[20:top, 70:122] == np.array(PHOTO_FACE, dtype=np.uint8)).all(), "the failure returned the model's redrawn face"
    assert (out[120:150, 80:115] == np.array(MODEL_GARMENT, dtype=np.uint8)).all(), "the fallback must still take the clothing from the model"


def test_even_a_broken_fallback_does_not_raise(service, parser, monkeypatch):
    def broken(_img):
        raise RuntimeError("parser model not loaded")

    service._pipeline = types.SimpleNamespace(hp_model=types.SimpleNamespace(predict=broken))
    monkeypatch.setattr(service, "_geometric_restore", broken)
    result = model_result()
    assert service._restore_or_result(photo(), result, "tops") is result      # the job still answers, and the log says why


def test_the_feather_is_a_separable_gaussian(service):
    mask = np.zeros((40, 30), dtype=np.float32)
    mask[18:22, 13:17] = 1.0
    out = service._blur(mask, 2.0)
    assert out.shape == mask.shape and out.dtype == np.float32
    assert abs(float(out.sum()) - 16.0) < 0.02, "a blur must not lose or add weight (the 4x4 block is 16 pixels)"
    assert out[20, 14] < 1.0, "the block centre must be softened, not kept at 1"
    assert 0.0 < out[20, 17] < 1.0, "just outside the block the feather has to be part way"
    assert out[20, 17] > out[20, 19] > 0.0, "the feather has to fall off with distance"


def test_a_phone_sized_picture_is_meted_out_tap_by_tap(service):
    """The old sliding-window blur asked numpy for a 6M x 61 float array (1.4 GB) on this size and a 5.4 GB one on a 24 MP photo."""
    big = np.zeros((2000, 3000), dtype=np.float32)
    big[900:1100, 1400:1600] = 1.0
    started = time.time()
    out = service._blur(big, 6.0)
    assert out.shape == big.shape and 0.0 < out[1000, 1500] <= 1.01
    assert time.time() - started < 60.0


def test_the_restore_runs_without_opencv(service):
    """The mask arithmetic is numpy only, so this test would fail on import of cv2 if it crept back in."""
    assert "import cv2" not in SERVICE.read_text(encoding="utf-8")
