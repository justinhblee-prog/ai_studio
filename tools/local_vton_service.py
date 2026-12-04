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
        job_id, person, garment, category = _queue.get()
        _set(job_id, status="running")
        try:
            result = _pipeline(person_image=person, garment_image=garment, category=category, garment_photo_type=os.environ.get("VTON_GARMENT_TYPE", "flat-lay"))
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
               x_local_token: str | None = Header(default=None)):
    _auth(x_local_token)
    if category not in CATEGORIES:
        raise HTTPException(422, f"category must be one of {sorted(CATEGORIES)}")
    p, g = _load(person, "person"), _load(garment, "garment")
    job_id = secrets.token_hex(16)
    with _lock:
        _jobs[job_id] = {"status": "queued", "error": None}
    try:
        _queue.put_nowait((job_id, p, g, category))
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
