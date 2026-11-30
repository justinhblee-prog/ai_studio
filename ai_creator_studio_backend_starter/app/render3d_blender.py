"""E-0b 5: the Blender render of a render3d job (MakeHuman body + minimal outfit, ``scripts/mh_render.py``).

The server's Python cannot import ``bpy`` (it needs Python 3.11), so a job starts that script in the interpreter named by ``BLENDER_PYTHON`` (a venv with bpy, numpy, pydantic, Pillow) and reads the
PNGs it writes. Off unless BOTH ``BLENDER_PYTHON`` and ``MH_DATA`` (MakeHuman's makehuman/data, CC0 assets) are set; callers check ``available()`` first. Pictures only: the
script never touches the network, an AI model or a paid service.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

from PIL import Image

from app import config

log = logging.getLogger(__name__)
_ONE_AT_A_TIME = threading.Semaphore(max(1, config.BLENDER_PARALLEL))      # Blender uses every core: more jobs than this wait their turn instead of all slowing down and timing out
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "mh_render.py"
SUPPORTED_KINDS = {"top", "bottom"}          # the minimal outfit: tee, jeans (+ sneakers with the jeans)
STILL_SIZE = (432, 768)


class BlenderRenderError(RuntimeError):
    pass


def available() -> bool:
    return bool(config.BLENDER_PYTHON and config.MH_DATA)


def supports(kinds: list[str]) -> bool:
    return set(kinds) <= SUPPORTED_KINDS


def _child_env() -> dict[str, str]:
    """The render process gets what it needs and none of the server's secrets (signing key, tokens, database settings)."""
    keep = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "LANG")
    return {**{k: os.environ[k] for k in keep if k in os.environ}, "MH_DATA": config.MH_DATA, "PYTHONUTF8": "1"}


def render(request: dict[str, Any], angles: list[int]) -> tuple[dict[int, Image.Image], dict[str, Any]]:
    """({angle: RGB picture}, body info {wanted, measured, max_abs_error_cm, clamped}). Raises BlenderRenderError if the process fails, times out, or leaves a picture out."""
    with tempfile.TemporaryDirectory(prefix="mh_render_") as tmp:
        job = {"sex": request["sex"], "measurements": request.get("measurements"), "garments": [g["kind"] for g in request["garments"]], "pose": request.get("pose") or "standing", "look": request.get("look"), "hair_style": request.get("hair_style") or "cap", "quality": request.get("quality") or "final", "top_mode": request.get("top_mode") or "wrap", "bottom_mode": request.get("bottom_mode") or "wrap", "fabric": request.get("fabric") or "cotton",
               "angles": angles, "size": list(STILL_SIZE), "samples": config.BLENDER_SAMPLES, "out_dir": tmp}
        try:
            with _ONE_AT_A_TIME:
                proc = subprocess.run([config.BLENDER_PYTHON, str(SCRIPT)], input=json.dumps(job), capture_output=True, text=True, timeout=config.BLENDER_TIMEOUT_S, env=_child_env(), check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("blender render did not run: %s", type(exc).__name__)
            raise BlenderRenderError(type(exc).__name__) from exc
        if proc.returncode != 0:
            log.warning("blender render exit %s: %s", proc.returncode, (proc.stderr or "")[-400:])     # the cause stays in the server log; the client only sees the job code
            raise BlenderRenderError(f"exit {proc.returncode}")
        try:
            info = json.loads((proc.stdout or "").strip().splitlines()[-1])["body"]
        except (IndexError, KeyError, ValueError):
            info = {}
        out: dict[int, Image.Image] = {}
        for a in angles:
            path = Path(tmp) / f"a{a:03d}.png"
            if not path.is_file():
                raise BlenderRenderError(f"no picture for {a}")
            im = Image.open(path)
            im.load()
            out[a] = im.convert("RGB")
        return out, info
