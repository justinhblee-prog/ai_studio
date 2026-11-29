"""E-0b step 2: app/mh_rig.py (MakeHuman rig + linear blend skinning driven by pose_rig's degrees). The synthetic-rig tests need only numpy; the real-rig tests need MakeHuman's
CC0 data (MH_DATA = makehuman/data) and are skipped when it is not present."""
import os

import pytest

np = pytest.importorskip("numpy")

from app import mh_body as mb, mh_rig as mr, pose_rig  # noqa: E402

HAS_DATA = bool(os.environ.get("MH_DATA")) and os.path.isfile(os.path.join(os.environ["MH_DATA"], "rigs", "default.mhskel"))
needs_data = pytest.mark.skipif(not HAS_DATA, reason="MH_DATA (MakeHuman makehuman/data) not set")


def _tiny_rig(arm_dx: float = 0.0):
    """root + one arm chain on each side with vertical arms (the elbow is straight below the shoulder), plus one vertex rigidly on each forearm and one on the root."""
    bones = ["root", "upperarm01.L", "lowerarm01.L", "upperarm01.R", "lowerarm01.R"]
    parent = [-1, 0, 1, 0, 3]
    heads = np.array([[0, 0, 0], [1, 4, 0], [1 + arm_dx, 2, 0], [-1, 4, 0], [-1 - arm_dx, 2, 0]], dtype=float)
    verts = np.array([[1 + arm_dx, 1, 0], [-1 - arm_dx, 1, 0], [0, 0, 0.5]], dtype=float)
    w = np.zeros((3, 5))
    w[0, 2], w[1, 4], w[2, 0] = 1, 1, 1
    return mr.Rig(bones, parent, heads, w), verts


def test_rest_pose_with_hanging_arms_changes_nothing():
    rig, verts = _tiny_rig()
    assert np.allclose(rig.skin(verts, {}), verts)


def test_elbow_rotates_about_its_own_head_and_keeps_distance():
    rig, verts = _tiny_rig()
    out = rig.skin(verts, {"elbow_r": (0.0, 0.0, -90.0)})                  # the app's right = MakeHuman .L (+x)
    pivot = rig.heads[rig.index["lowerarm01.L"]]
    assert np.linalg.norm(out[0] - pivot) == pytest.approx(np.linalg.norm(verts[0] - pivot))
    assert np.allclose(out[0], pivot + np.array([-1.0, 0.0, 0.0]), atol=1e-9)
    assert np.allclose(out[1], verts[1]) and np.allclose(out[2], verts[2]), "the other arm and the root do not move"


def test_a_child_follows_its_parent_joint():
    rig, verts = _tiny_rig()
    out = rig.skin(verts, {"shoulder_l": (0.0, 0.0, 90.0)})                # app left = MakeHuman .R (-x): the whole arm swings about the shoulder
    shoulder = rig.heads[rig.index["upperarm01.R"]]
    assert np.linalg.norm(out[1] - shoulder) == pytest.approx(np.linalg.norm(verts[1] - shoulder))
    assert not np.allclose(out[1], verts[1])


def test_an_a_pose_arm_is_adducted_to_hang():
    rig, verts = _tiny_rig(arm_dx=1.0)                                    # elbow 1 dm further out than the shoulder over 2 dm of height -> about 26.6 degrees out
    out = rig.skin(verts, {})
    elbow_after = rig.matrices({})[rig.index["lowerarm01.L"]] @ np.append(rig.heads[rig.index["lowerarm01.L"]], 1.0)
    shoulder = rig.heads[rig.index["upperarm01.L"]]
    angle = np.degrees(np.arctan2(abs(elbow_after[0] - shoulder[0]), shoulder[1] - elbow_after[1]))
    assert angle == pytest.approx(mr.ARM_HANG_DEG, abs=0.01)
    assert out[0][0] < verts[0][0], "the arm moved toward the body"


def test_vertex_normals_of_a_triangle_point_up():
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 0, -1]], dtype=float)           # counter-clockwise seen from +y
    n = mr.vertex_normals(v, np.array([[0, 1, 2]]))
    assert np.allclose(n, [[0, 1, 0]] * 3)


def test_edge_strain_reports_stretch_and_pinch():
    rest = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
    posed = rest * np.array([2.0, 1.0, 1.0])
    s = mr.edge_strain(rest, posed, np.array([[0, 1, 2]]))
    assert s["max"] == pytest.approx(2.0) and s["min"] == pytest.approx(1.0)       # the x-edge doubles, the y-edge is unchanged


@needs_data
def test_real_rig_loads_and_every_body_vertex_is_weighted():
    data = mb.BodyData.load()
    rest, _ = mb.build(data, "female")
    rig = mr.Rig.load(data, rest)
    assert len(rig.bones) == 163
    sub = np.unique(data.tris)
    assert np.allclose(rig.weights[sub].sum(axis=1), 1.0), "every body vertex has skin weights that sum to 1"


@needs_data
def test_real_poses_move_the_right_limbs():
    data = mb.BodyData.load()
    rest, _ = mb.build(data, "female")
    rig = mr.Rig.load(data, rest)
    foot_l, foot_r = rig.index["foot.L"], rig.index["foot.R"]            # .L = app right (+x)
    walk = rig.skin(rest, pose_rig.POSE_DEGREES["walking"])
    fl = np.where(rig.weights[:, foot_l] > 0.99)[0]
    fr = np.where(rig.weights[:, foot_r] > 0.99)[0]
    assert walk[fr][:, 2].mean() > walk[fl][:, 2].mean() + 1.0, "walking: the app's left foot (MakeHuman .R) is forward (+z), the right one back"
    standing = rig.skin(rest, pose_rig.POSE_DEGREES["standing"])
    legs = np.where(rig.weights[:, rig.index["upperleg01.L"]] > 0.99)[0]
    assert np.allclose(standing[legs], rest[legs]), "standing leaves the legs alone"
    sit = rig.skin(rest, pose_rig.POSE_DEGREES["sitting"])
    body = np.unique(data.tris)
    assert 105 < (sit[body][:, 1].max() - sit[body][:, 1].min()) * 10 < 135, "sitting is about three quarters of the standing height"


@needs_data
def test_pose_report_has_all_poses_and_finite_numbers():
    data = mb.BodyData.load()
    rest, _ = mb.build(data, "male")
    rig = mr.Rig.load(data, rest)
    rep = mr.pose_report(data, rig, rest)
    assert list(rep) == list(pose_rig.POSES)
    for r in rep.values():
        assert r["strain"]["min"] > 0 and r["strain"]["median"] == pytest.approx(1.0, abs=0.01)
        assert all(isinstance(c, int) and c >= 0 for c in r["contact"].values())
