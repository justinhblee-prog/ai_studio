"""PC engine for the local demo: picture -> 3D model (.glb) with TripoSR (MIT) behind a tiny API. Demo / PoC only.

Run it inside the TripoSR checkout, with the virtual environment that has torch + the TripoSR requirements (torchmcubes may be replaced by a scikit-image shim, see docs):

    python local_i23d_service.py [--token <secret>] [--host 127.0.0.1] [--port 8901] [--mc-resolution 256]

API (the server side adapter is app/providers/local_i23d.py):
    GET  /health            -> {"ok": true, "model_loaded": true}
    POST /convert (multipart: image)  -> the .glb bytes (model/gltf-binary)      header X-Local-Token when a token is set

One picture at a time (a busy engine answers 429). Nothing is written to disk and nothing is kept after the answer. Bind 127.0.0.1 only; a container reaches it through host.docker.internal.
"""
import argparse
import hmac
import io
import os
import tempfile
import threading

import numpy as np
import uvicorn
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
FOREGROUND_RATIO = 0.85

app = FastAPI(title="local-i23d-service")
_model = None
_rembg_session = None
_token = ""
_mc_resolution = 256
_device = "cuda:0"
_busy = threading.Lock()


def _auth(token):
    if _token and not (token and hmac.compare_digest(token, _token)):
        raise HTTPException(401, "token required")


def _prepare(raw: bytes) -> Image.Image:
    """Same preparation as TripoSR's run.py: cut the background, centre the subject, grey background."""
    from tsr.utils import remove_background, resize_foreground
    try:
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > MAX_PIXELS:
            raise HTTPException(413, "resolution too large")
        image = image.convert("RGB")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "cannot read image")
    image = remove_background(image, _rembg_session)
    image = resize_foreground(image, FOREGROUND_RATIO)
    arr = np.array(image).astype(np.float32) / 255.0
    arr = arr[:, :, :3] * arr[:, :, 3:4] + (1 - arr[:, :, 3:4]) * 0.5
    return Image.fromarray((arr * 255.0).astype(np.uint8))


@app.get("/health")
def health():
    return {"ok": True, "model_loaded": _model is not None}


def _orient_up(mesh):
    """TripoSR meshes of tall subjects come out with the long axis sideways: stand the long axis up (+Y) and put the wider end (shoulders) on top."""
    import numpy as np
    import trimesh
    v = np.asarray(mesh.vertices)
    ext = v.max(axis=0) - v.min(axis=0)
    ax = int(np.argmax(ext))
    if ax == 1 or ext[ax] < 1.25 * max(ext[i] for i in range(3) if i != ax):
        return mesh                      # already upright, or not a tall subject
    t = (v[:, ax] - v[:, ax].min()) / max(ext[ax], 1e-9)
    others = [i for i in range(3) if i != ax]
    def width(sel):
        p = v[sel][:, others]
        return float((p.max(axis=0) - p.min(axis=0)).sum()) if len(p) else 0.0
    head_high = width(t > 0.75) >= width(t < 0.25)      # wider end = upper body
    m = np.eye(4)
    if ax == 0:                                           # x -> y
        m[:2, :2] = [[0, -1], [1, 0]] if head_high else [[0, 1], [-1, 0]]
    else:                                                 # z -> y
        m[1:3, 1:3] = [[0, 1], [-1, 0]] if head_high else [[0, -1], [1, 0]]
    mesh = mesh.copy()
    mesh.apply_transform(m)
    return mesh


def _with_material(glb: bytes) -> bytes:
    """trimesh writes vertex colours without a material; viewers then assume a fully metallic one and draw it black."""
    import json, struct
    n = struct.unpack("<I", glb[12:16])[0]
    j = json.loads(glb[20:20 + n])
    j["materials"] = [{"pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.85}, "doubleSided": True}]
    for me in j.get("meshes", []):
        for pr in me.get("primitives", []):
            pr["material"] = 0
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    rest = glb[20 + n:]
    out = glb[:12] + struct.pack("<I", len(js)) + glb[16:20] + js + rest
    return out[:8] + struct.pack("<I", len(out)) + out[12:]


@app.post("/convert")
def convert(image: UploadFile = File(...), x_local_token: str | None = Header(default=None)):
    _auth(x_local_token)
    raw = image.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "too large (max 15MB)")
    if not _busy.acquire(blocking=False):
        raise HTTPException(429, "busy, try again later")
    try:
        import torch
        prepared = _prepare(raw)
        with torch.no_grad():
            scene_codes = _model([prepared], device=_device)
        meshes = _model.extract_mesh(scene_codes, True, resolution=_mc_resolution)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mesh.glb")
            _orient_up(meshes[0]).export(path)
            with open(path, "rb") as handle:
                data = _with_material(handle.read())
        return Response(data, media_type="model/gltf-binary")
    except HTTPException:
        raise
    except Exception as exc:   # the type name only: no details leave this machine
        raise HTTPException(500, f"conversion failed: {type(exc).__name__}")
    finally:
        _busy.release()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8901)
    ap.add_argument("--token", default=os.environ.get("I23D_SERVICE_TOKEN", ""))
    ap.add_argument("--mc-resolution", type=int, default=256)
    ap.add_argument("--device", default="cuda:0")
    a = ap.parse_args()
    _token, _mc_resolution, _device = a.token, a.mc_resolution, a.device
    import rembg
    from tsr.system import TSR
    _rembg_session = rembg.new_session()
    _model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
    _model.renderer.set_chunk_size(8192)
    _model.to(_device)
    uvicorn.run(app, host=a.host, port=a.port)
