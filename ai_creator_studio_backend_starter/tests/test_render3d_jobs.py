"""R-ENGINE-10: the own3d ``render3d`` job (mock): flag closed by default, request checks, pictures from several angles, rotating MP4, roles, limits, failure states."""
import hashlib
import io
import os

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import config, garments, render3d_jobs, render3d_scene, render3d_soft, video_mp4
from app.main import app
from tests.test_photo_steps_api import auth, env  # noqa: F401  (wa: owner a + viewer c, wb: owner b)
from tests.test_video_mp4 import ffmpeg  # noqa: F401

client = TestClient(app)
BASE = "/v1/workspaces/wa/render3d-jobs"
FAST = {"sex": "female", "mp4": False}                      # pictures only: no ffmpeg needed


@pytest.fixture
def opened(env, monkeypatch):
    monkeypatch.setattr(config, "RENDER3D_ENABLED", True)
    return env


def create(body, who="a", ws="wa"):
    return client.post(f"/v1/workspaces/{ws}/render3d-jobs", headers=auth(who), json=body)


def poll(job_id, who="a", ws="wa"):
    r = client.get(f"/v1/workspaces/{ws}/render3d-jobs/{job_id}", headers=auth(who))
    assert r.status_code == 200, r.text
    return r.json()


def stored(env, asset_id):
    return next((env["tmp"] / "private").glob(f"{asset_id}.*"))


def test_the_flag_is_off_by_default_and_a_closed_feature_answers_409_after_the_usual_checks(env):
    assert config.RENDER3D_ENABLED is False
    r = create(FAST)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "RENDER3D_CLOSED"
    assert client.get(BASE, headers=auth("a")).status_code == 409 and client.get(BASE + "/r3d_x", headers=auth("a")).status_code == 409
    assert client.post(BASE, json=FAST).status_code == 401, "sign-in is checked first"
    assert create(FAST, who="b").status_code in (403, 404), "so is membership"
    assert create(FAST, who="c").status_code == 403, "and the role (a viewer cannot make jobs)"


def test_a_job_is_queued_then_polled_to_five_pictures_that_differ_and_are_not_blank(opened):
    r = create({**FAST, "garments": [{"kind": "dress", "id": "sample"}], "measurements": {"height_cm": 170, "chest_cm": 92}})
    assert r.status_code == 202, r.text
    first = r.json()
    assert first["status"] == "queued" and first["job_id"].startswith("r3d_") and first["images"] == [] and first["mp4"] is None and first["engine"] == "own3d-mock"
    job = poll(first["job_id"])
    assert job["status"] == "succeeded" and job["error_code"] is None and job["finished_at"] and job["mp4"] is None
    assert [i["angle"] for i in job["images"]] == [0, 45, 90, 180, 270]
    assert job["qc"]["passed"] is True and all(s >= render3d_jobs.MIN_PAINTED_SHARE for s in job["qc"]["painted_share"].values()) and job["qc"]["fits"][0]["penetrations"] == 0
    digests = set()
    for image in job["images"]:
        meta = client.get(f"/v1/assets/{image['asset_id']}", headers=auth("a")).json()
        assert meta["media_type"] == "image/png"
        with Image.open(stored(opened, image["asset_id"])) as png:
            assert png.size == render3d_jobs.STILL_SIZE
        digests.add(hashlib.sha256(stored(opened, image["asset_id"]).read_bytes()).hexdigest())
    assert len(digests) == 5, "every angle is a different picture"
    assert poll(first["job_id"], who="c")["status"] == "succeeded", "a viewer can read"
    assert [j["job_id"] for j in client.get(BASE, headers=auth("a")).json()["items"]] == [first["job_id"]]


def test_the_same_request_draws_the_same_pixels_and_garments_and_body_change_the_picture(opened):
    def front(body):
        job = poll(create({**body, "angles": [0]}).json()["job_id"])
        return stored(opened, job["images"][0]["asset_id"]).read_bytes()
    plain, again = front(FAST), front(FAST)
    assert plain == again, "deterministic"
    assert front({**FAST, "garments": [{"kind": "jacket", "id": "sample"}]}) != plain
    assert front({**FAST, "measurements": {"height_cm": 190}}) != plain
    assert front({**FAST, "sex": "male"}) != plain
    assert front({**FAST, "bg": "studio"}) != plain


@pytest.mark.parametrize("bad, code", [
    ({**FAST, "measurements": {"height_cm": 100}}, "RENDER3D_MEASUREMENT_INVALID"),
    ({**FAST, "measurements": {"sleeve_cm": 50}}, "RENDER3D_MEASUREMENT_INVALID"),
    ({**FAST, "garments": [{"kind": "dress", "id": "sample"}, {"kind": "top", "id": "sample"}]}, "RENDER3D_GARMENT_CONFLICT"),
    ({**FAST, "garments": [{"kind": "top", "id": "sample"}, {"kind": "top", "id": "sample"}]}, "RENDER3D_GARMENT_CONFLICT"),
    ({**FAST, "garments": [{"kind": "skirt", "id": "sample"}, {"kind": "bottom", "id": "sample"}]}, "RENDER3D_GARMENT_CONFLICT"),
    ({**FAST, "garments": [{"kind": "top", "id": "my-library-shirt"}]}, "RENDER3D_GARMENT_UNKNOWN"),
    ({**FAST, "garments": [{"kind": "top", "id": "sample-top-male"}]}, "RENDER3D_GARMENT_UNKNOWN"),
])
def test_bad_requests_are_refused_before_anything_is_made(opened, bad, code):
    r = create(bad)
    assert r.status_code == 422 and r.json()["detail"]["code"] == code
    assert client.get(BASE, headers=auth("a")).json()["items"] == []


@pytest.mark.parametrize("bad", [{"angles": []}, {"angles": [0, 0]}, {"angles": [10]}, {"angles": [360]}, {"angles": list(range(0, 135, 15))}, {"sex": "robot"}, {"bg": "red"},
                                 {"garments": [{"kind": "hat"}]}, {"extra": 1}, {"garments": [{"kind": "top"}] * 4}])
def test_malformed_bodies_are_422(opened, bad):
    assert create({**FAST, **bad}).status_code == 422


def test_other_angles_and_all_kinds_with_a_compatible_set_work(opened):
    job = poll(create({**FAST, "garments": [{"kind": "jacket"}, {"kind": "skirt"}], "angles": [15, 135, 345]}).json()["job_id"])
    assert job["status"] == "succeeded" and [i["angle"] for i in job["images"]] == [15, 135, 345]


def test_a_viewer_cannot_make_a_job_and_another_workspace_cannot_read_it(opened):
    assert create(FAST, who="c").status_code == 403
    job_id = create(FAST).json()["job_id"]
    assert client.get(f"/v1/workspaces/wb/render3d-jobs/{job_id}", headers=auth("b")).status_code == 404
    assert client.get(f"/v1/workspaces/wa/render3d-jobs/{job_id}", headers=auth("b")).status_code in (403, 404)


def test_the_daily_limit_stops_a_workspace(opened, monkeypatch):
    monkeypatch.setattr(config, "RENDER3D_DAILY_LIMIT", 1)
    assert create(FAST).status_code == 202
    r = create(FAST)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "RENDER3D_DAILY_LIMIT"


def test_a_garment_that_cannot_be_fitted_fails_the_job_and_stores_nothing(opened, monkeypatch):
    def refuse(*args, **kwargs):
        raise garments.GarmentError(["the fitted garment would pass through the body at 3 vertices"])
    monkeypatch.setattr(render3d_scene, "deform_garment", refuse)
    job = poll(create({**FAST, "garments": [{"kind": "top"}]}).json()["job_id"])
    assert job["status"] == "failed" and job["error_code"] == "FIT_REFUSED" and job["images"] == [] and job["mp4"] is None
    assert len(list((opened["tmp"] / "private").glob("*.png"))) == 1, "only the fixture's own upload exists: the failed job stored no picture"


def test_a_blank_picture_fails_the_quality_check_and_is_not_delivered(opened, monkeypatch):
    monkeypatch.setattr(render3d_soft, "render", lambda tris, angle, size=(360, 640), **kw: Image.new("RGB", size, kw.get("background", (242, 242, 242))))
    job = poll(create(FAST).json()["job_id"])
    assert job["status"] == "failed" and job["error_code"] == "QC_FAILED" and job["images"] == [] and job["qc"]["passed"] is False


def test_an_unexpected_error_ends_the_job_as_failed_without_echoing_the_cause(opened, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(render3d_jobs, "build_scene", boom)
    job = poll(create(FAST).json()["job_id"])
    assert job["status"] == "failed" and job["error_code"] == "RENDER_FAILED" and "secret" not in str(job)


def test_without_ffmpeg_an_mp4_request_is_refused_loudly_and_nothing_is_stored(opened, monkeypatch):
    monkeypatch.setattr(video_mp4, "find_ffmpeg", lambda: None)
    r = create({"sex": "male", "mp4": True})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "FFMPEG_MISSING"
    assert client.get(BASE, headers=auth("a")).json()["items"] == []
    assert create({"sex": "male", "mp4": False}).status_code == 202, "pictures alone need no ffmpeg"


def test_the_rotating_mp4_is_a_real_five_second_video_saved_as_an_asset(opened, ffmpeg):
    job = poll(create({"sex": "female", "garments": [{"kind": "dress"}], "angles": [0, 90]}).json()["job_id"])
    assert job["status"] == "succeeded", job
    mp4 = job["mp4"]
    assert mp4["seconds"] == 5 and mp4["size"] == [720, 1280] and mp4["cuts"] == 8
    asset = client.get(f"/v1/assets/{mp4['asset_id']}", headers=auth("a")).json()
    assert asset["asset_kind"] == "video" and asset["media_type"] == "video/mp4"
    probe = video_mp4.probe_mp4(stored(opened, mp4["asset_id"]).read_bytes())
    assert (probe["width"], probe["height"], probe["frames"], probe["codec"], probe["faststart"]) == (720, 1280, 120, "avc1", True)
    assert "ai_generated=false" in probe["comment"] and job["qc"]["mp4"]["passed"] is True


@pytest.mark.parametrize("sql", ["SELECT COUNT(*) AS n FROM render3d_jobs WHERE workspace_id=? AND created_at>=?",
                                 "SELECT * FROM render3d_jobs WHERE workspace_id=? ORDER BY created_at DESC, job_id LIMIT 100"])
def test_the_workspace_queries_of_the_job_table_use_its_index(sql):
    """B-11: the per-workspace day count and list are answered through the index, not by scanning the table."""
    import sqlite3
    db = sqlite3.connect(":memory:")
    render3d_jobs._init(db)
    plan = [r[-1] for r in db.execute("EXPLAIN QUERY PLAN " + sql, ("ws", "2026-01-01")[:sql.count("?")]).fetchall()]
    assert any("USING" in step and "INDEX" in step for step in plan) and not any(step.startswith("SCAN render3d_jobs") for step in plan), plan


def test_the_job_records_the_render_check_but_it_does_not_decide_delivery(opened, monkeypatch):
    """R-ENGINE-11: qc.render_check is a RECORD (the body showing through a garment is a finding, not a failed job); qc.passed stays the blank-picture check."""
    job = poll(create({**FAST, "garments": [{"kind": "top"}], "angles": [0, 90]}).json()["job_id"])
    check = job["qc"]["render_check"]
    assert job["status"] == "succeeded" and check["method"] == "render-cuts.v1" and check["angles"] == [0, 90] and check["garments"][0]["kind"] == "top"
    assert check["garments"][0]["colour_distance_max"] <= check["thresholds"]["max_colour_distance"] and all(v is None for v in check["not_judged"].values())
    none = poll(create({**FAST}).json()["job_id"])
    assert none["status"] == "succeeded" and none["qc"]["render_check"]["garments"] == [] and none["qc"]["render_check"]["passed"] is None, "no garment, nothing to judge"


def test_a_posed_photo_render_job_makes_pictures_and_the_poses_are_listed(opened):
    r = client.get(f"{BASE}/poses", headers=auth("c"))
    assert r.status_code == 200 and [p["id"] for p in r.json()["poses"]] == ["standing", "walking", "hand_on_hip", "sitting", "arms_raised"]
    made = create({**FAST, "garments": [{"kind": "top"}], "angles": [0, 90], "pose": "sitting", "renderer": "photo"})
    assert made.status_code == 202, made.text
    job = poll(made.json()["job_id"])
    assert job["status"] == "succeeded", job
    assert job["request"]["pose"] == "sitting" and job["request"]["renderer"] == "photo" and [i["angle"] for i in job["images"]] == [0, 90]
    soft = create({**FAST, "garments": [{"kind": "top"}], "angles": [0]})
    standing = poll(soft.json()["job_id"])
    assert standing["status"] == "succeeded" and standing["request"]["pose"] == "standing" and standing["request"]["renderer"] == "soft"


def test_pose_and_renderer_are_checked_and_the_poses_list_is_closed_with_the_flag(env):
    assert client.get(f"{BASE}/poses", headers=auth("a")).json()["detail"]["code"] == "RENDER3D_CLOSED"
    assert create({**FAST, "pose": "dancing"}).status_code in (409, 422)


# ---- E-0b 5: the MakeHuman + Blender engine. A fake interpreter script stands in for scripts/mh_render.py (real Blender is not installed in CI): it records the job it was given and writes pictures.
FAKE_RENDER = r'''
import json, os, sys, time
from PIL import Image, ImageDraw
job = json.load(sys.stdin)
open(os.environ["FAKE_LOG"], "w").write(json.dumps({**job, "env_has_secret": "ASSET_SIGNING_SECRET" in os.environ, "env_mh": os.environ.get("MH_DATA")}))
if os.environ.get("FAKE_MODE") == "fail":
    sys.exit(3)
t0 = time.time()
if os.environ.get("FAKE_MODE") == "slow":
    time.sleep(0.4)
for a in job["angles"]:
    im = Image.new("RGB", tuple(job["size"]), (120, 120, 125))
    if os.environ.get("FAKE_MODE") != "flat":
        ImageDraw.Draw(im).ellipse((100 + a // 3, 80, 300, 600), fill=(220, 200, 190))
    im.save(os.path.join(job["out_dir"], "a%03d.png" % a))
with open(os.environ["FAKE_LOG"] + ".spans", "a") as f:
    f.write("%f %f\n" % (t0, time.time()))
print(json.dumps({"ok": True, "body": {"wanted": job["measurements"] or {}, "measured": {}, "max_abs_error_cm": 0.0, "clamped": []}}))
'''


@pytest.fixture
def blender(opened, monkeypatch, tmp_path):
    import sys
    from app import render3d_blender
    script = tmp_path / "fake_mh_render.py"
    script.write_text(FAKE_RENDER, encoding="utf-8")
    monkeypatch.setattr(render3d_blender, "SCRIPT", script)
    monkeypatch.setattr(config, "BLENDER_PYTHON", sys.executable)
    monkeypatch.setattr(config, "MH_DATA", str(tmp_path))
    monkeypatch.setenv("ASSET_SIGNING_SECRET", "must-not-reach-the-render-process")
    real = render3d_blender._child_env
    monkeypatch.setattr(render3d_blender, "_child_env", lambda: {**real(), "FAKE_LOG": str(tmp_path / "job.json"), "FAKE_MODE": os.environ.get("FAKE_MODE", "")})
    return tmp_path / "job.json"


OUTFIT = [{"kind": "top", "id": "sample"}, {"kind": "bottom", "id": "sample"}]


def test_blender_is_refused_loudly_when_it_is_not_installed_and_photo_quietly_stays_on_own3d(opened):
    r = create({**FAST, "renderer": "blender", "garments": OUTFIT})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "RENDER3D_BLENDER_MISSING"
    job = poll(create({**FAST, "renderer": "photo", "garments": OUTFIT}).json()["job_id"])
    assert job["status"] == "succeeded" and "engine" not in job["qc"], "the old engine made it"


def test_with_blender_installed_photo_means_blender_for_a_tee_and_jeans_and_the_job_carries_the_request(blender):
    import json
    r = create({**FAST, "renderer": "photo", "garments": OUTFIT, "pose": "walking", "measurements": {"height_cm": 175, "waist_cm": 80}})
    assert r.status_code == 202, r.text
    job = poll(r.json()["job_id"])
    assert job["status"] == "succeeded" and job["qc"]["engine"] == "mh-blender" and job["qc"]["passed"] is True
    assert [i["angle"] for i in job["images"]] == [0, 45, 90, 180, 270]
    sent = json.loads(blender.read_text())
    assert (sent["sex"], sent["garments"], sent["pose"], sent["angles"], sent["measurements"]) == ("female", ["top", "bottom"], "walking", [0, 45, 90, 180, 270], {"height_cm": 175, "waist_cm": 80})
    assert job["qc"]["body"]["clamped"] == [] and job["qc"]["body"]["wanted"]["height_cm"] == 175, "the body info the script printed reaches the job"
    assert sent["size"] == [432, 768] and sent["out_dir"].startswith(("/", "C:", "c:")), "an absolute output folder"


def test_an_outfit_blender_cannot_dress_falls_back_for_photo_and_is_refused_for_blender(blender):
    skirt = [{"kind": "skirt", "id": "sample"}]
    job = poll(create({**FAST, "renderer": "photo", "garments": skirt}).json()["job_id"])
    assert job["status"] == "succeeded" and "engine" not in job["qc"], "own3d-photo draws the skirt"
    r = create({**FAST, "renderer": "blender", "garments": skirt})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RENDER3D_GARMENT_UNSUPPORTED"


def test_blender_also_makes_the_turntable_cuts_when_an_mp4_is_asked(blender, ffmpeg):
    import json
    job = poll(create({"sex": "male", "renderer": "blender", "garments": OUTFIT, "angles": [0, 90], "mp4": True}).json()["job_id"])
    assert job["status"] == "succeeded" and job["mp4"]["asset_id"] and [i["angle"] for i in job["images"]] == [0, 90]
    assert json.loads(blender.read_text())["angles"] == sorted(set([0, 90]) | set(render3d_jobs.CUT_ANGLES))


@pytest.mark.parametrize("mode,code", [("fail", "BLENDER_RENDER_FAILED"), ("flat", "QC_FAILED")])
def test_a_failed_or_blank_blender_render_fails_the_job_and_stores_nothing(blender, monkeypatch, env, mode, code):
    monkeypatch.setenv("FAKE_MODE", mode)
    before = len(list((env["tmp"] / "private").glob("*")))                       # the fixture's own upload is already there
    job = poll(create({**FAST, "renderer": "blender", "garments": OUTFIT}).json()["job_id"])
    assert job["status"] == "failed" and job["error_code"] == code and job["images"] == []
    assert len(list((env["tmp"] / "private").glob("*"))) == before, "nothing was stored"


def test_the_poses_list_names_the_blender_renderer_only_when_it_is_installed(blender):
    ids = [r["id"] for r in client.get(BASE + "/poses", headers=auth("a")).json()["renderers"]]
    assert ids == ["soft", "photo", "blender"]


def test_the_render_process_gets_no_server_secrets(blender):
    import json
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT}).json()["job_id"])
    sent = json.loads(blender.read_text())
    assert sent["env_has_secret"] is False and sent["env_mh"] == config.MH_DATA


def test_blender_renders_run_one_at_a_time(blender, monkeypatch):
    import threading
    from app import render3d_blender
    monkeypatch.setenv("FAKE_MODE", "slow")
    request = {"sex": "female", "measurements": None, "garments": [{"kind": "top"}], "pose": "standing"}
    threads = [threading.Thread(target=render3d_blender.render, args=(request, [0])) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    spans = sorted(tuple(float(x) for x in line.split()) for line in (blender.parent / "job.json.spans").read_text().splitlines())
    assert len(spans) == 3 and all(a_end <= b_start + 0.05 for (_, a_end), (b_start, _) in zip(spans, spans[1:])), "no two renders overlapped"


def test_look_colours_reach_the_render_and_are_checked(blender):
    import json
    look = {"skin": 2, "hair": 0x221100, "top": 0xD01010, "bottom": 0x203060}
    job = poll(create({**FAST, "renderer": "blender", "garments": OUTFIT, "look": look}).json()["job_id"])
    assert job["status"] == "succeeded" and {k: v for k, v in json.loads(blender.read_text())["look"].items() if v is not None} == look     # unset fields travel as None
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT}).json()["job_id"])
    assert json.loads(blender.read_text())["look"] is None, "no look = today's colours"
    for bad in ({"skin": 4}, {"top": -1}, {"hair": 0x1000000}, {"shirt": 1}):
        r = create({**FAST, "look": bad})
        assert r.status_code == 422, bad
    assert create({**FAST, "look": {"hair": -1}}).status_code == 202, "hair -1 is the studio's 'default hair'"


def test_hair_style_reaches_the_render_and_is_checked(blender):
    import json
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT, "hair_style": "strands"}).json()["job_id"])
    assert json.loads(blender.read_text())["hair_style"] == "strands"
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT}).json()["job_id"])
    assert json.loads(blender.read_text())["hair_style"] == "cap", "no choice = the short cap"
    assert create({**FAST, "hair_style": "afro"}).status_code == 422


def test_top_mode_and_fabric_reach_the_render_and_are_checked(blender):
    import json
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT, "top_mode": "pattern", "bottom_mode": "pattern", "fabric": "silk"}).json()["job_id"])
    sent = json.loads(blender.read_text())
    assert (sent["top_mode"], sent["bottom_mode"], sent["fabric"]) == ("pattern", "pattern", "silk")
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT}).json()["job_id"])
    sent = json.loads(blender.read_text())
    assert (sent["top_mode"], sent["bottom_mode"], sent["fabric"]) == ("wrap", "wrap", "cotton"), "no choice = the wraps and cotton"
    assert create({**FAST, "bottom_mode": "baggy"}).status_code == 422
    assert create({**FAST, "top_mode": "knitted"}).status_code == 422
    assert create({**FAST, "fabric": "leather"}).status_code == 422


def test_a_pattern_over_the_garment_colours_reaches_the_render_and_is_checked(blender):
    import json
    look = {"top": 0x2255AA, "top_pattern": "stripe", "bottom_pattern": "dot", "pattern_colour": 0xFFFFFF}
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT, "look": look}).json()["job_id"])
    assert {k: v for k, v in json.loads(blender.read_text())["look"].items() if v is not None} == look
    for bad in ({"top_pattern": "floral"}, {"bottom_pattern": 3}, {"pattern_colour": -1}):
        assert create({**FAST, "look": bad}).status_code == 422, bad


def test_quality_reaches_the_render_and_is_checked(blender):
    import json
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT, "quality": "preview"}).json()["job_id"])
    assert json.loads(blender.read_text())["quality"] == "preview"
    poll(create({**FAST, "renderer": "blender", "garments": OUTFIT}).json()["job_id"])
    assert json.loads(blender.read_text())["quality"] == "final", "no choice = final"
    assert create({**FAST, "quality": "draft"}).status_code == 422
