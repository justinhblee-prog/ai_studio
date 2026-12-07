"""Local picture -> 3D service for the demo (TRELLIS.2 4B, runs on an 8 GB GPU in about 2 minutes).

Run it inside the TRELLIS.2 checkout (the stableprojectorz Windows fork) with its virtual environment:

    python local_i23d_service.py [--token <secret>] [--host 127.0.0.1] [--port 8901]

API (the server side adapter is app/providers/local_i23d.py), same as the Stable Fast 3D service it replaces:
    GET  /health            -> {"ok": true, "model_loaded": true}
    POST /convert (multipart: image)  -> the .glb bytes (model/gltf-binary)      header X-Local-Token when a token is set

One picture at a time (a busy engine answers 429). Nothing is kept after the answer. Bind 127.0.0.1 only;
a container reaches it through host.docker.internal.

Licence note: TRELLIS.2 code and weights are MIT. The texture baking uses nvdiffrast, whose licence (NVIDIA Source Code License)
is NON-COMMERCIAL: fine for a demo or internal evaluation, to be cleared with NVIDIA before a paid service.
"""
import argparse
import hmac
import io
import os
import sys
import tempfile
import threading

os.environ["OPENCV_IO_ENABLE_OPENEXR"] = "1"
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "garbage_collection_threshold:0.65"
os.environ["TORCHDYNAMO_DISABLE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uvicorn
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
PIPELINE_TYPE = os.environ.get("I23D_PIPELINE", "1024_cascade")
FACES = int(os.environ.get("I23D_FACES", "60000"))
TEXTURE = int(os.environ.get("I23D_TEXTURE_SIZE", "2048"))
SEED = int(os.environ.get("I23D_SEED", "42"))

app = FastAPI(title="local-i23d-service")
_pipeline = None
_token = ""
_busy = threading.Lock()


def _auth(token):
    if _token and not (token and hmac.compare_digest(token, _token)):
        raise HTTPException(401, "token required")


def _read_image(raw: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > MAX_PIXELS:
            raise HTTPException(413, "resolution too large")
        return image.convert("RGBA")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "cannot read image")


@app.get("/health")
def health():
    return {"ok": True, "model_loaded": _pipeline is not None}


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
        import o_voxel
        img = _read_image(raw)
        _pipeline.cuda()
        with torch.no_grad():
            _, latents = _pipeline.run(img, seed=SEED, pipeline_type=PIPELINE_TYPE, return_latent=True)
            shape_slat, tex_slat, res = latents
            mesh = _pipeline.decode_latent(shape_slat, tex_slat, res)[0]
            mesh.attrs = mesh.attrs.float()
            del shape_slat, tex_slat, latents
            for _, m in _pipeline.models.items():
                m.cpu()
            torch.cuda.empty_cache()
            glb = o_voxel.postprocess.to_glb(
                vertices=mesh.vertices, faces=mesh.faces, attr_volume=mesh.attrs, coords=mesh.coords,
                attr_layout=_pipeline.pbr_attr_layout, grid_size=res,
                aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
                decimation_target=FACES, texture_size=TEXTURE, remesh=True, remesh_band=1, remesh_project=0,
                use_tqdm=False)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mesh.glb")
            glb.export(path)
            with open(path, "rb") as handle:
                data = handle.read()
        if os.environ.get("I23D_FACE_REPROJECT", "0") == "1":
            try:
                from face_reproject import reproject_face   # sharper face from the source photo
                data = reproject_face(data, raw)
            except Exception:
                pass
        return Response(data, media_type="model/gltf-binary")
    except HTTPException:
        raise
    except Exception as exc:   # the type name only: no details leave this machine
        raise HTTPException(500, f"conversion failed: {type(exc).__name__}")
    finally:
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
        _busy.release()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8901)
    ap.add_argument("--token", default=os.environ.get("I23D_SERVICE_TOKEN", ""))
    a = ap.parse_args()
    _token = a.token
    from pipeline_worker import _apply_patches   # Windows patches of the fork (flex_gemm without triton)
    _apply_patches()
    from trellis2.pipelines import Trellis2ImageTo3DPipeline
    _pipeline = Trellis2ImageTo3DPipeline.from_pretrained("microsoft/TRELLIS.2-4B")
    _pipeline.cuda()
    uvicorn.run(app, host=a.host, port=a.port)
