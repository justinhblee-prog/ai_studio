"""Local picture -> 3D service for the demo (Stable Fast 3D, runs on an 8 GB GPU in about 15 s).

Run it inside the Stable Fast 3D checkout with its virtual environment (torch + requirements + texture_baker + uv_unwrapper):

    python local_i23d_service.py [--token <secret>] [--host 127.0.0.1] [--port 8901] [--weights <folder or HF repo>]

API (the server side adapter is app/providers/local_i23d.py):
    GET  /health            -> {"ok": true, "model_loaded": true}
    POST /convert (multipart: image)  -> the .glb bytes (model/gltf-binary)      header X-Local-Token when a token is set

One picture at a time (a busy engine answers 429). Nothing is written to disk and nothing is kept after the answer. Bind 127.0.0.1 only;
a container reaches it through host.docker.internal.

Licence note: Stable Fast 3D is under the Stability AI Community License (free below USD 1M annual revenue, above that an enterprise licence).
"""
import argparse
import hmac
import io
import os
import tempfile
import threading

import uvicorn
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
FOREGROUND_RATIO = 0.85
TEXTURE_RESOLUTION = int(os.environ.get("I23D_TEXTURE_RESOLUTION", "1024"))

app = FastAPI(title="local-i23d-service")
_model = None
_rembg_session = None
_token = ""
_device = "cuda"
_busy = threading.Lock()


def _auth(token):
    if _token and not (token and hmac.compare_digest(token, _token)):
        raise HTTPException(401, "token required")


def _prepare(raw: bytes) -> Image.Image:
    """Cut the background, centre the subject (same preparation as the project's run.py)."""
    from sf3d.utils import remove_background, resize_foreground
    try:
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > MAX_PIXELS:
            raise HTTPException(413, "resolution too large")
        image = image.convert("RGBA")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "cannot read image")
    image = remove_background(image, _rembg_session)
    return resize_foreground(image, FOREGROUND_RATIO)


@app.get("/health")
def health():
    return {"ok": True, "model_loaded": _model is not None}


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
            if "cuda" in _device:
                with torch.autocast(device_type="cuda", dtype=torch.bfloat16):
                    mesh, _ = _model.run_image([prepared], bake_resolution=TEXTURE_RESOLUTION, remesh="none", vertex_count=-1)
            else:
                mesh, _ = _model.run_image([prepared], bake_resolution=TEXTURE_RESOLUTION, remesh="none", vertex_count=-1)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mesh.glb")
            mesh.export(path, include_normals=True)
            with open(path, "rb") as handle:
                data = handle.read()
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
    ap.add_argument("--weights", default=os.environ.get("I23D_WEIGHTS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "weights")))
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    _token, _device = a.token, a.device
    import rembg
    import torch
    from sf3d.system import SF3D
    if "cuda" in _device and not torch.cuda.is_available():
        _device = "cpu"
    _rembg_session = rembg.new_session()
    _model = SF3D.from_pretrained(a.weights, config_name="config.yaml", weight_name="model.safetensors")
    _model.to(_device)
    _model.eval()
    uvicorn.run(app, host=a.host, port=a.port)
