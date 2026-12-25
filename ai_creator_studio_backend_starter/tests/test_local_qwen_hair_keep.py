"""`_keep_model_hair` in `tools/local_qwen/local_qwen_service.py`: the whole hair the model drew is kept for a top / dress try-on.

The parser's hair label is coarse and, on the photo, also covers the old garment seen between the strands at the collar and the
shoulder (a grey hood wedge, a white tee edge).  `_restore()` therefore takes every pixel the model labels hair for tops /
one-pieces / outfit (not only a narrow seam around the garment), every photo hair-label pixel the model repainted itself, and
the photo's skin (`torso`) the model repainted right beside the hair (a hair lock the parser split between hair and skin) -
except over the photo's face (eyes, nose, mouth, ears), the model's face drawing and the plain background.  The mask
arithmetic is plain numpy, so the helper is exercised directly here without the GPU engine's OpenCV / FASHN parser.
"""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "tools" / "local_qwen" / "local_qwen_service.py"

HAIR, FACE, TOP, TORSO, BG = 2, 1, 3, 16, 0
W, H = 80, 100


@pytest.fixture(scope="module")
def service():
    saved = sys.modules.get("requests")
    if saved is None:
        sys.modules["requests"] = types.ModuleType("requests")   # only used inside _comfy() at run time
    spec = importlib.util.spec_from_file_location("local_qwen_service_hair_keep_under_test", SERVICE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        if saved is None:
            sys.modules.pop("requests", None)
    return module


def _scene():
    """Photo: face in the middle of the head, hair around it, top below, plain background at the sides."""
    seg_p = np.full((H, W), BG, dtype=np.uint8)
    seg_p[10:34, 30:50] = FACE
    seg_p[4:10, 22:58] = HAIR            # crown of the head, far from any garment
    seg_p[10:34, 22:30] = HAIR           # hair beside the face
    seg_p[34:70, 22:58] = TOP            # the old garment
    near = np.zeros((H, W), dtype=bool)
    near[2:74, 18:62] = True
    m0 = np.zeros((H, W), dtype=np.uint8)
    m0[40:70, 22:58] = 1                 # the garment body the restore already replaces
    return seg_p, m0, near


def test_the_whole_hair_the_model_drew_is_kept_not_only_a_seam(service):
    seg_p, m0, near = _scene()
    seg_r = np.full((H, W), TOP, dtype=np.uint8)
    seg_r[4:34, 22:58] = HAIR            # all the hair the model drew, the crown included
    out = service._keep_model_hair(m0, seg_p, seg_r, near, HAIR, FACE)
    want = (seg_r == HAIR) & (seg_p != BG) & (seg_p != FACE)
    assert (out[want] == 1).all(), "model hair far from the garment (the crown) must be kept too"
    assert (out[4:10, 22:58] == 1).all(), "the crown hair is nowhere near the garment mask"
    assert out.dtype == m0.dtype and out.shape == m0.shape


def test_the_photo_face_and_the_model_face_are_never_taken(service):
    seg_p, m0, near = _scene()
    seg_r = np.full((H, W), HAIR, dtype=np.uint8)
    out = service._keep_model_hair(m0, seg_p, seg_r, near, HAIR, FACE)
    assert (out[10:34, 30:50] == 0).all(), "the face (eyes, nose, mouth, ears) may never be taken from the model"
    assert (out[10:34, 22:30] == 1).all(), "the hair beside the face is still the model's"
    seg_r2 = np.full((H, W), HAIR, dtype=np.uint8)
    seg_p2 = seg_p.copy()
    seg_p2[10:34, 22:30] = HAIR
    seg_r2[10:34, 22:30] = FACE          # the model redrew a face there instead
    out2 = service._keep_model_hair(m0, seg_p2, seg_r2, near, HAIR, FACE)
    assert (out2[10:34, 22:30] == 0).all(), "a model face drawing is never taken either"


def test_plain_background_and_the_area_away_from_the_person_are_left_to_the_photo(service):
    seg_p, m0, near = _scene()
    seg_r = np.full((H, W), HAIR, dtype=np.uint8)   # a bad parse: the model calls everything hair
    out = service._keep_model_hair(m0, seg_p, seg_r, near, HAIR, FACE)
    assert (out[seg_p == BG] == 0).all(), "pixels the photo has as plain background must not come from the model"
    outside = ~near & (seg_p != BG)
    assert (out[outside] == 0).all(), "the model's hair is only kept near the person"
    seg_r_bg = seg_r.copy()
    seg_r_bg[4:10, 22:58] = BG
    out_bg = service._keep_model_hair(m0, seg_p, seg_r_bg, near, HAIR, FACE)
    assert (out_bg[4:10, 22:58] == 0).all(), "where the model drew background the photo keeps its own pixel"


def test_the_photo_hair_label_over_the_old_shoulder_comes_from_the_model(service):
    seg_p, _m0, near = _scene()
    seg_p[36:50, 22:40] = HAIR           # the photo's coarse hair label over the old shoulder / white tee edge
    seg_r = np.full((H, W), BG, dtype=np.uint8)
    seg_r[34:70, 22:58] = TOP            # the model drew the new garment there
    out = service._keep_model_hair(m0=(seg_r == TOP).astype(np.uint8), seg_p=seg_p, seg_r=seg_r, near=near, hair_id=HAIR, face_id=FACE)
    assert (out[36:50, 22:40] == 1).all(), "the photo's old hair sliver there must not restore over the new garment"
    assert (out[70:80, 22:58] == 0).all(), "the model's garment label alone is not hair and adds nothing"


def test_photo_skin_repainted_beside_the_hair_is_kept_but_skin_elsewhere_stays_the_photos(service):
    seg_p, _m0, near = _scene()
    seg_p[34:46, 22:30] = TORSO          # the parser called the hair lock on the neck "skin"
    seg_r = np.full((H, W), BG, dtype=np.uint8)
    seg_r[34:70, 22:58] = TORSO          # the model drew bare skin there (hair moved away)
    repainted = np.zeros((H, W), dtype=bool)
    repainted[34:46, 22:30] = True
    beside = np.zeros((H, W), dtype=bool)
    beside[30:50, 20:40] = True
    out = service._keep_model_hair(np.zeros((H, W), np.uint8), seg_p, seg_r, near, HAIR, FACE, TORSO, repainted, beside)
    assert (out[34:46, 22:30] == 1).all(), "skin the model repainted next to the hair is the model's"
    away = np.zeros((H, W), dtype=bool)
    out2 = service._keep_model_hair(np.zeros((H, W), np.uint8), seg_p, seg_r, near, HAIR, FACE, TORSO, repainted, away)
    assert (out2[34:46, 22:30] == 0).all(), "skin far from the hair (or not repainted) keeps the photo's pixel"
    not_repainted = np.zeros((H, W), dtype=bool)
    out3 = service._keep_model_hair(np.zeros((H, W), np.uint8), seg_p, seg_r, near, HAIR, FACE, TORSO, not_repainted, beside)
    assert (out3[34:46, 22:30] == 0).all(), "skin the model left alone keeps the photo's pixel"


def test_existing_mask_is_kept_and_a_missing_hair_label_changes_nothing(service):
    seg_p, m0, near = _scene()
    seg_r = np.full((H, W), HAIR, dtype=np.uint8)
    out = service._keep_model_hair(m0, seg_p, seg_r, near, HAIR, FACE)
    assert (out[m0 == 1] == 1).all(), "what the restore already replaced stays replaced"
    assert np.array_equal(service._keep_model_hair(m0, seg_p, seg_r, near, -1, FACE), m0)
    assert np.array_equal(service._keep_model_hair(m0, seg_p, seg_r, near, None, FACE), m0)


def test_a_parser_without_a_face_label_does_not_block_the_hair(service):
    seg_p, m0, near = _scene()
    seg_r = np.full((H, W), HAIR, dtype=np.uint8)
    out = service._keep_model_hair(m0, seg_p, seg_r, near, HAIR, -1)
    assert (out[seg_p != BG] == 1).all()


def test_restore_uses_the_helper_for_tops_one_pieces_and_outfits_with_a_top_only(service):
    text = SERVICE.read_text(encoding="utf-8")
    assert 'm0 = _keep_model_hair(m0, seg_p, _sr, near, _hid, _fid, _tid, _repainted, _beside)' in text
    assert 'if category in ("tops", "one-pieces", "outfit") and (category != "outfit" or not sl or {"top", "dress"} & sl):' in text
    assert "cv2.dilate(m0, np.ones((41, 41), np.uint8)).astype(bool)" not in text, "the 41px seam window around the garment is gone"
