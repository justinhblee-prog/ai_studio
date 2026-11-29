"""E-0b (answer 86 A): the whole API path with the REAL Blender render - POST a job, poll it, read the pictures - not the fake script of test_render3d_jobs.py.

Runs only where ``bpy`` (Python 3.11) and MakeHuman's CC0 data are present: the CI ``blender`` job and the engine container (``MH_DATA`` set). Everywhere else it is skipped.
"""
import os
import sys

import pytest
from PIL import Image

from app import config, render3d_blender
from tests.test_photo_steps_api import auth, env  # noqa: F401  (workspaces wa + users)
from tests.test_render3d_jobs import OUTFIT, create, opened, poll, stored  # noqa: F401  (opened: the flag on)

import importlib.util

pytestmark = pytest.mark.skipif(not os.environ.get("MH_DATA") or importlib.util.find_spec("bpy") is None, reason="needs bpy and MH_DATA (CI blender job / engine container)")


def test_a_job_through_the_api_is_really_rendered_by_blender_and_stored(opened, monkeypatch):
    monkeypatch.setattr(config, "BLENDER_PYTHON", sys.executable)
    monkeypatch.setattr(config, "MH_DATA", os.environ["MH_DATA"])
    assert render3d_blender.available()
    r = create({"sex": "female", "mp4": False, "renderer": "blender", "garments": OUTFIT, "angles": [0, 90], "measurements": {"height_cm": 170, "chest_cm": 90}})
    assert r.status_code == 202, r.text
    job = poll(r.json()["job_id"])
    assert job["status"] == "succeeded" and job["qc"]["engine"] == "mh-blender" and job["qc"]["passed"] is True, job
    assert [i["angle"] for i in job["images"]] == [0, 90]
    assert job["qc"]["body"]["measured"]["height_cm"] == pytest.approx(170, abs=2)
    sizes = set()
    for image in job["images"]:
        with Image.open(stored(opened, image["asset_id"])) as png:
            sizes.add(png.size)
            assert len(png.convert("L").getcolors(maxcolors=1 << 20)) > 200, "a real lit picture, not a flat one"
    assert sizes == {(432, 768)}
