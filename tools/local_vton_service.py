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


# Put the original pixels back everywhere except the garment area. The model draws the whole picture again, so the face, hair, hands, legs,
# shoes and background drift a little from the photo; only the clothing (and the arms or legs it uncovers) should come from the model.
# It also brings the full resolution of the photo back (the model answers at 576 x 768).
_COVER_EXTRA = {"tops": ["arms"], "bottoms": ["legs"], "one-pieces": ["arms", "legs"]}


_sr_model = None


def _sr_up(img: Image.Image, tile: int = 256, pad: int = 16) -> Image.Image:
    """x4 super-resolution (Real-ESRGAN x4plus via spandrel), tiled to stay within ~1GB of GPU memory.
    The weights file is looked up in VTON_SR_WEIGHTS (default: next to this script's sr folder)."""
    import numpy as np
    import torch
    global _sr_model
    if _sr_model is None:
        from spandrel import ModelLoader
        wp = os.environ.get("VTON_SR_WEIGHTS", r"C:\dev\ais_local\sr\RealESRGAN_x4plus.pth")
        _sr_model = ModelLoader().load_from_file(wp).to("cuda").eval().half()
    a = torch.from_numpy(np.asarray(img.convert("RGB")).astype(np.float32) / 255).permute(2, 0, 1)[None].half()
    _, _, H, W = a.shape
    out = torch.zeros(1, 3, H * 4, W * 4, dtype=torch.float16)
    for y in range(0, H, tile):
        for x in range(0, W, tile):
            y0, x0 = max(0, y - pad), max(0, x - pad)
            y1, x1 = min(H, y + tile + pad), min(W, x + tile + pad)
            with torch.no_grad():
                o = _sr_model(a[:, :, y0:y1, x0:x1].to("cuda")).cpu()
            oy, ox = (y - y0) * 4, (x - x0) * 4
            hh, ww = min(tile, H - y) * 4, min(tile, W - x) * 4
            out[:, :, y * 4:y * 4 + hh, x * 4:x * 4 + ww] = o[:, :, oy:oy + hh, ox:ox + ww]
    r = (out[0].float().clamp(0, 1).permute(1, 2, 0).numpy() * 255 + 0.5).astype(np.uint8)
    return Image.fromarray(r)


def _restore(person: Image.Image, result: Image.Image, category: str, sr_on: bool = False) -> Image.Image:
    import numpy as np
    import cv2
    from fashn_human_parser import BODY_COVERAGE_TO_LABELS, CATEGORY_TO_BODY_COVERAGE, LABELS_TO_IDS
    hp = _pipeline.hp_model
    w, h = person.size
    src = result
    if sr_on:
        try:
            src = _sr_up(result)   # sharper garment area; falls back to the plain result if it fails
        except Exception:
            src = result
    res = src.resize((w, h), Image.LANCZOS)
    names = list(BODY_COVERAGE_TO_LABELS[CATEGORY_TO_BODY_COVERAGE[category]]) + _COVER_EXTRA[category]
    ids = [LABELS_TO_IDS[n] for n in names]

    def parse(img):
        seg = np.asarray(hp.predict(img))
        if seg.shape != (h, w):
            seg = cv2.resize(seg.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
        return np.isin(seg, ids)

    mask = parse(person) | parse(result)
    k = max(3, int(round(min(w, h) / 160)))
    mask = cv2.dilate(mask.astype(np.uint8), np.ones((k, k), np.uint8)).astype(np.float32)
    sigma = max(1.5, min(w, h) / 400)
    mask = cv2.GaussianBlur(mask, (0, 0), sigma)[..., None]
    out = np.asarray(res).astype(np.float32) * mask + np.asarray(person).astype(np.float32) * (1.0 - mask)
    return Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8))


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
            out_img = result.images[0]
            if (opts.get("restore") or os.environ.get("VTON_RESTORE", "1")) in ("1", "true"):
                try:
                    out_img = _restore(person, out_img, category,
                                       sr_on=(opts.get("sr") or os.environ.get("VTON_SR", "1")) in ("1", "true", True))
                except Exception:   # never lose the result because of the extra step
                    pass
            buf = io.BytesIO()
            out_img.save(buf, format="PNG")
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
               steps: str = Form(""), guidance: str = Form(""), segfree: str = Form(""), gtype: str = Form(""), noprep: str = Form(""), seed: str = Form(""), restore: str = Form(""), sr: str = Form(""),
               x_local_token: str | None = Header(default=None)):
    _auth(x_local_token)
    if category not in CATEGORIES:
        raise HTTPException(422, f"category must be one of {sorted(CATEGORIES)}")
    p, g = _load(person, "person"), _load(garment, "garment")
    job_id = secrets.token_hex(16)
    with _lock:
        _jobs[job_id] = {"status": "queued", "error": None}
    try:
        _queue.put_nowait((job_id, p, g, category, {"steps": steps, "guidance": guidance, "segfree": segfree, "gtype": gtype, "noprep": noprep, "seed": seed, "restore": restore, "sr": sr}))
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
