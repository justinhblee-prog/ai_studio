"""PC engine for the local demo: FASHN VTON v1.5 behind a tiny job API. Demo / PoC only.

Run it inside the fashn-vton-1.5 checkout (its virtual environment active, CUDA PyTorch installed):

    pip install fastapi uvicorn python-multipart
    python local_vton_service.py --weights-dir ./weights [--token <secret>] [--host 127.0.0.1] [--port 8900]

API (the server side adapter is app/providers/local_vton.py):
    GET  /health                -> {"ok": true, "model_loaded": true}
    POST /jobs   (multipart: person, garment, category)  -> {"id": <32 hex>}     header X-Local-Token when a token is set
    GET  /jobs/<id>             -> {"status": "queued|running|succeeded|failed", "error": ...}   (same header)
    GET  /result/<id>.png       -> the picture (no header: the 128-bit random id is the secret; it is only reachable from this machine by default)

One picture at a time (a GPU with 8 GB), at most 20 waiting jobs, the last 50 results are kept in memory. Jobs do not survive a restart.
Bind 127.0.0.1 only. If a container cannot reach it that way, use --host 0.0.0.0 AND a token AND keep the port closed in the firewall.
"""
import argparse
import hmac
import io
import os
import queue
import re
import secrets
import threading
from collections import OrderedDict

import uvicorn
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

CATEGORIES = {"tops", "bottoms", "one-pieces"}
MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
KEEP_JOBS = 50
_ID = re.compile(r"^[0-9a-f]{32}$")

app = FastAPI(title="local-vton-service")
_pipeline = None
_token = ""
_jobs: "OrderedDict[str, dict]" = OrderedDict()
_results: dict = {}
_lock = threading.Lock()
_queue: "queue.Queue" = queue.Queue(maxsize=20)


def _auth(token):
    if _token and not (token and hmac.compare_digest(token, _token)):
        raise HTTPException(401, "token required")


def _load(upload: UploadFile, name: str) -> Image.Image:
    raw = upload.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, f"{name}: too large (max 15MB)")
    try:
        img = Image.open(io.BytesIO(raw))
        if img.width * img.height > MAX_PIXELS:
            raise HTTPException(413, f"{name}: resolution too large")
        return img.convert("RGB")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, f"{name}: cannot read image")



def _prep_garment(img: Image.Image) -> Image.Image:
    """Make whatever garment picture was given easier for the engine: crop to the garment, pad to 3:4, upscale small pictures."""
    try:
        import numpy as np
        a = np.asarray(img.convert("RGB")).astype("int16")
        h, w = a.shape[:2]
        k = max(2, min(h, w) // 40)
        corners = np.concatenate([a[:k, :k].reshape(-1, 3), a[:k, -k:].reshape(-1, 3), a[-k:, :k].reshape(-1, 3), a[-k:, -k:].reshape(-1, 3)])
        bg = np.median(corners, axis=0)
        diff = np.abs(a - bg).sum(axis=2) > 40
        ys, xs = np.where(diff)
        if len(ys) > 50:
            y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            if (y1 - y0) * (x1 - x0) > 0.02 * h * w:
                m = int(0.06 * max(y1 - y0, x1 - x0))
                img = img.crop((max(0, x0 - m), max(0, y0 - m), min(w, x1 + m), min(h, y1 + m)))
        cw, ch = img.size
        tw, th = (cw, int(round(cw * 4 / 3))) if ch / cw < 4 / 3 else (int(round(ch * 3 / 4)), ch)
        canvas = Image.new("RGB", (tw, th), tuple(int(v) for v in bg))
        canvas.paste(img, ((tw - cw) // 2, (th - ch) // 2))
        if th < 1024:
            s = 1024 / th
            canvas = canvas.resize((int(tw * s), 1024), Image.LANCZOS)
        return canvas
    except Exception:
        return img


def _set(job_id, **fields):
    with _lock:
        if job_id in _jobs:
            _jobs[job_id].update(fields)


def _evict():
    with _lock:
        while len(_jobs) > KEEP_JOBS:
            old, _ = _jobs.popitem(last=False)
            _results.pop(old, None)


def _worker():
    while True:
        job_id, person, garment, category, opts = _queue.get()
        _set(job_id, status="running")
        try:
            if os.environ.get("VTON_PREP", "1") == "1" and not opts.get("noprep"):
                garment = _prep_garment(garment)
            kw = dict(garment_photo_type=opts.get("gtype") or os.environ.get("VTON_GARMENT_TYPE", "flat-lay"),
                      num_timesteps=int(opts.get("steps") or os.environ.get("VTON_STEPS", "30")),
                      guidance_scale=float(opts.get("guidance") or os.environ.get("VTON_GUIDANCE", "1.5")),
                      seed=int(opts.get("seed") or os.environ.get("VTON_SEED", "42")),
                      segmentation_free=(opts.get("segfree") or os.environ.get("VTON_SEGFREE", "1")) in ("1", "true", True))
            result = _pipeline(person_image=person, garment_image=garment, category=category, **kw)
            buf = io.BytesIO()
            result.images[0].save(buf, format="PNG")
            with _lock:
                _results[job_id] = buf.getvalue()
            _set(job_id, status="succeeded")
        except Exception as exc:  # the type name only: no details leave this machine
            _set(job_id, status="failed", error=type(exc).__name__)
        finally:
            _evict()


@app.get("/health")
def health():
    return {"ok": True, "model_loaded": _pipeline is not None}


@app.post("/jobs")
def create_job(person: UploadFile = File(...), garment: UploadFile = File(...), category: str = Form(...),
               steps: str = Form(""), guidance: str = Form(""), segfree: str = Form(""), gtype: str = Form(""), noprep: str = Form(""), seed: str = Form(""),
               x_local_token: str | None = Header(default=None)):
    _auth(x_local_token)
    if category not in CATEGORIES:
        raise HTTPException(422, f"category must be one of {sorted(CATEGORIES)}")
    p, g = _load(person, "person"), _load(garment, "garment")
    job_id = secrets.token_hex(16)
    with _lock:
        _jobs[job_id] = {"status": "queued", "error": None}
    try:
        _queue.put_nowait((job_id, p, g, category, {"steps": steps, "guidance": guidance, "segfree": segfree, "gtype": gtype, "noprep": noprep, "seed": seed}))
    except queue.Full:
        with _lock:
            _jobs.pop(job_id, None)
        raise HTTPException(429, "busy, try again later")
    return {"id": job_id}


@app.get("/jobs/{job_id}")
def job_status(job_id: str, x_local_token: str | None = Header(default=None)):
    _auth(x_local_token)
    with _lock:
        job = _jobs.get(job_id) if _ID.match(job_id) else None
        if job is None:
            raise HTTPException(404, "unknown job")
        return dict(job)


@app.get("/result/{name}")
def result(name: str):
    job_id = name[:-4] if name.endswith(".png") else ""
    with _lock:
        data = _results.get(job_id) if _ID.match(job_id) else None
    if data is None:
        raise HTTPException(404, "unknown result")
    return Response(data, media_type="image/png")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights-dir", default="./weights")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8900)
    ap.add_argument("--token", default=os.environ.get("VTON_SERVICE_TOKEN", ""))
    a = ap.parse_args()
    _token = a.token
    from fashn_vton import TryOnPipeline
    _pipeline = TryOnPipeline(weights_dir=a.weights_dir)
    threading.Thread(target=_worker, daemon=True).start()
    uvicorn.run(app, host=a.host, port=a.port)
