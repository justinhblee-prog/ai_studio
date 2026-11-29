"""E-0b step 1: app/mh_body.py (MakeHuman macro blending, tape-style measuring, slider solving). The math tests need only numpy; the two data tests need MakeHuman's CC0 data
(MH_DATA = makehuman/data) and are skipped when it is not present (the data is 116 MB and is not stored in this repository)."""
import math
import os

import pytest

np = pytest.importorskip("numpy")

from app import mh_body as mb  # noqa: E402

HAS_DATA = bool(os.environ.get("MH_DATA")) and os.path.isfile(os.path.join(os.environ["MH_DATA"], "3dobjs", "base.obj"))
needs_data = pytest.mark.skipif(not HAS_DATA, reason="MH_DATA (MakeHuman makehuman/data) not set")


def test_macro_weights_default_female_is_the_universal_average_target():
    w = mb.macro_weights(0.0, 25, 0.5, 0.5, 0.5, 0.5)
    assert w["universal-female-young-averagemuscle-averageweight.target"] == pytest.approx(1.0)
    assert not any("male-" in k.replace("female-", "") for k in w), "no male target for a female body"
    assert sum(v for k, v in w.items() if k.startswith("universal-")) == pytest.approx(1.0)
    assert sum(v for k, v in w.items() if k.split("-")[0] in ("african", "asian", "caucasian")) == pytest.approx(1.0)


def test_macro_weights_sliders_mix_and_sum_to_one():
    w = mb.macro_weights(0.25, 60, 0.75, 0.25, 0.9, 0.8, (1, 0, 0))
    assert sum(v for k, v in w.items() if k.startswith("universal-")) == pytest.approx(1.0)
    young = 1 - (60 - 25) / 65                                       # age 60: share of 'young'; the rest is 'old'
    assert w["universal-male-young-maxmuscle-minweight.target"] == pytest.approx(0.25 * young * 0.5 * 0.5)     # male 0.25 x young x muscle .75 -> max .5 x weight .25 -> min .5
    assert w["universal-female-old-maxmuscle-minweight.target"] == pytest.approx(0.75 * (1 - young) * 0.5 * 0.5)
    assert any(k.startswith("height/male-old-") and k.endswith("-maxheight.target") for k in w) and not any(k.endswith("-minheight.target") for k in w)
    assert any(k.endswith("-idealproportions.target") for k in w) and not any(k.endswith("-uncommonproportions.target") for k in w)
    assert all(k.startswith("african-") for k in w if k.split("-")[0] in ("african", "asian", "caucasian"))


def test_macro_weights_age_limits():
    assert not any("young" in k for k in mb.macro_weights(0, 90, .5, .5, .5, .5)), "90 years is all 'old'"
    assert not any("-old" in k for k in mb.macro_weights(0, 25, .5, .5, .5, .5)), "25 years is all 'young'"
    for bad in (24.9, 90.1):
        with pytest.raises(ValueError):
            mb.macro_weights(0, bad, .5, .5, .5, .5)


def test_hull_perimeter_square_and_circle():
    sq = np.array([[0, 0], [1, 0], [1, 1], [0, 1], [0.5, 0.5], [0.2, 0.7]], dtype=float)
    assert mb.hull_perimeter(sq) == pytest.approx(4.0)
    t = np.linspace(0, 2 * math.pi, 200, endpoint=False)
    assert mb.hull_perimeter(np.stack([2 * np.cos(t), 2 * np.sin(t)], 1)) == pytest.approx(4 * math.pi, rel=1e-3)


def _cylinder(cx: float, r: float, h: float, n: int = 48, base: int = 0):
    verts, tris = [], []
    for level, y in enumerate((0.0, h)):
        for i in range(n):
            a = 2 * math.pi * i / n
            verts.append([cx + r * math.cos(a), y, r * math.sin(a)])
    for i in range(n):
        j = (i + 1) % n
        tris += [[base + i, base + j, base + n + i], [base + j, base + n + j, base + n + i]]
    return verts, tris


def test_slice_and_torso_perimeter_choose_the_loop_on_the_centre_line():
    v1, t1 = _cylinder(0.0, 1.0, 2.0)
    v2, t2 = _cylinder(5.0, 0.4, 2.0, base=len(v1))                 # an "arm" off to the side
    verts, tris = np.array(v1 + v2), np.array(t1 + t2)
    loops = mb.slice_loops(verts, tris, 1.0)
    assert len(loops) == 2
    assert mb.torso_perimeter(verts, tris, 1.0) == pytest.approx(2 * math.pi * 1.0, rel=5e-3)
    assert mb.torso_perimeter(verts, tris, 3.0) == 0.0                # the plane misses the body


@needs_data
def test_default_bodies_measure_plausibly():
    data = mb.BodyData.load()
    f = mb.measure(data, mb.build(data, "female")[0])
    m = mb.measure(data, mb.build(data, "male")[0])
    assert 150 < f["height_cm"] < 175 and 165 < m["height_cm"] < 190 and m["height_cm"] > f["height_cm"]
    assert f["waist_cm"] < f["chest_cm"] < f["hips_cm"] + 15 and 55 < f["waist_cm"] < 85 and 75 < m["chest_cm"] < 115


@needs_data
def test_solver_matches_a_real_body_and_flags_an_impossible_one():
    data = mb.BodyData.load()
    ok = mb.solve(data, "female", {"height_cm": 152, "chest_cm": 78, "waist_cm": 60, "hips_cm": 86})
    assert ok["max_abs_error_cm"] < 0.5 and not ok["clamped"]
    bad = mb.solve(data, "female", {"height_cm": 210, "chest_cm": 150, "waist_cm": 60, "hips_cm": 160})
    assert bad["max_abs_error_cm"] > 5 and bad["clamped"], "a body the targets cannot reach is reported, not faked"


@needs_data
def test_the_presets_are_reached_within_two_cm_and_the_renderer_groups_exist():
    data = mb.BodyData.load()
    assert {"body", "helper-hair", "helper-l-eye", "helper-r-eye"} <= set(data.quads), "the render script cuts hair and eyes from these groups"
    for sex, target in mb.PRESET_CM.items():
        assert mb.solve(data, sex, target)["max_abs_error_cm"] < 2.0, sex
