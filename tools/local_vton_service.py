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
For a server outside this PC, reach it through a tunnel instead of opening the port: tools/start_local_vton_tunnel.sh (Cloudflare Tunnel) and
docs/EXTERNAL_DEPLOYMENT_GUIDE.md. The tunnel address goes into the server's LOCAL_VTON_BASE_URL, the token into LOCAL_VTON_TOKEN.

Restore step (VTON_RESTORE, on by default): the model redraws the whole picture, so the photo's own pixels are put back outside the clothing and
always over the face, hair and hat (the parser's face/hair/hat/sunglasses labels plus a margin). If the parser cannot run, the head is kept from
an uncropped top strip and the clothing is taken from a middle band, so a failure never quietly returns the model's redrawn face.
"""
import argparse
import hmac
import io
import logging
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
_log = logging.getLogger("local-vton")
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

# The head is protected a second time, on top of the clothing mask: the model happily paints a neck, a shoulder, a hood or a collar over the
# chin and the hair, and a garment label that grew a little is enough to erase a face. These labels are always taken from the photo again.
# The set differs between parser releases, so every name is looked up in LABELS_TO_IDS and the missing ones are skipped.
_HEAD_LABELS = ("face", "hair", "hat", "sunglasses", "head")
# Last resort when the parser cannot find a face at all (a bad photo, a label set without a face): the top of the picture, which is where a
# head sits in the full-body photos this demo takes.
_HEAD_TOP_SHARE = 0.18
# Last resort when the parser fails completely: the band where the clothing of that category normally is, as (from, to) of the picture height.
_GEOMETRIC_BAND = {"tops": (0.18, 0.70), "bottoms": (0.55, 0.99), "one-pieces": (0.18, 0.99)}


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


# The mask arithmetic below is plain numpy: the service needs no OpenCV, so the restore step can also be tested on a machine without it.


def _labels_to_ids(names) -> list:
    """The ids this parser build actually has for those labels; a name it does not know is skipped, never guessed."""
    from fashn_human_parser import LABELS_TO_IDS
    return sorted({LABELS_TO_IDS[n] for n in names if n in LABELS_TO_IDS})


def _nearest(mask, w: int, h: int):
    """Resize a label map to (w, h) without inventing ids between neighbours (OpenCV's INTER_NEAREST)."""
    import numpy as np
    m = np.asarray(mask)
    if m.ndim == 3:
        m = m[..., 0]
    ys = (np.arange(h) * m.shape[0] // h).clip(0, m.shape[0] - 1)
    xs = (np.arange(w) * m.shape[1] // w).clip(0, m.shape[1] - 1)
    return m[ys][:, xs]


def _dilate(mask, radius: int):
    """Square max filter (the same shape as cv2.dilate with a (2r+1) kernel), separable, numpy only."""
    import numpy as np
    m = np.asarray(mask).astype(bool)
    r = max(1, int(radius))
    for axis in (0, 1):
        if r >= m.shape[axis]:
            continue
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        p = np.pad(m, pad, mode="edge")
        acc = m.copy()
        n = m.shape[axis]
        for d in range(1, r + 1):
            hi = [slice(None), slice(None)]
            lo = [slice(None), slice(None)]
            hi[axis] = slice(d, d + n)
            lo[axis] = slice(r - d, r - d + n)
            acc |= p[tuple(hi)]
            acc |= p[tuple(lo)]
        m = acc
    return m


def _conv1d(a, kernel, axis: int):
    """One separable pass of a 1D kernel along an axis, accumulated kernel tap by kernel tap.

    A sliding-window view would be one line, but numpy copies it for the multiply: a 24 MP photo (4000x6000) then asks for a 5.4 GB array and the
    restore dies on a picture a phone takes. Tap by tap touches one array of the picture's size, so the memory stays bounded at any size."""
    import numpy as np
    n = a.shape[axis]
    r = kernel.size // 2
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r, r)
    padded = np.pad(a, pad, mode="edge")
    out = np.zeros_like(a)
    for i, tap in enumerate(kernel):
        window = [slice(None)] * a.ndim
        window[axis] = slice(i, i + n)
        out += tap * padded[tuple(window)]
    return out


def _blur(mask, sigma: float):
    """Gaussian blur of a 0..1 mask (separable, numpy only) - the feather that keeps the composite seam invisible."""
    import numpy as np
    sigma = max(0.5, float(sigma))
    r = max(1, int(round(3 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    kernel = np.exp(-(x * x) / (2.0 * sigma * sigma))
    kernel = (kernel / kernel.sum()).astype(np.float32)
    out = np.asarray(mask).astype(np.float32)
    for axis in (0, 1):
        if r >= out.shape[axis]:
            continue
        out = _conv1d(out, kernel, axis)
    return out


def _parse(img: Image.Image, ids, w: int, h: int):
    """Boolean map of the pixels this picture gives one of those labels."""
    import numpy as np
    seg = np.asarray(_pipeline.hp_model.predict(img))
    if seg.shape != (h, w):
        seg = _nearest(seg, w, h)
    return np.isin(seg, ids)


def _cover_mask(person: Image.Image, result: Image.Image, category: str):
    """Where the model's clothing should replace the photo: the clothing labels of either picture, grown a little and feathered."""
    import numpy as np
    from fashn_human_parser import BODY_COVERAGE_TO_LABELS, CATEGORY_TO_BODY_COVERAGE
    w, h = person.size
    names = list(BODY_COVERAGE_TO_LABELS[CATEGORY_TO_BODY_COVERAGE[category]]) + _COVER_EXTRA[category]
    ids = _labels_to_ids(names)
    if not ids:
        raise LookupError(f"the parser knows none of the labels {names}")
    mask = _parse(person, ids, w, h) | _parse(result, ids, w, h)
    k = max(3, int(round(min(w, h) / 160)))
    return _blur(_dilate(mask, k // 2).astype(np.float32), max(1.5, min(w, h) / 400))


def _head_guard_geometric(w: int, h: int):
    """1.0 over the top of the picture, feathered: the face is not allowed to come from the model even when the parser found nothing."""
    import numpy as np
    guard = np.zeros((h, w), dtype=np.float32)
    guard[:max(1, int(round(h * _HEAD_TOP_SHARE)))] = 1.0
    return np.maximum(_blur(guard, max(2.0, min(w, h) / 300)), guard)


def _head_guard(person: Image.Image, result: Image.Image):
    """1.0 inside the face, hair and hat of either picture (so no model pixel may land there), feathered just outside the margin."""
    import numpy as np
    w, h = person.size
    ids = _labels_to_ids(_HEAD_LABELS)
    if not ids:
        raise LookupError("the parser knows no face or hair label")
    found = _parse(person, ids, w, h) | _parse(result, ids, w, h)
    if not found.any():
        raise LookupError("no face or hair in the pictures")
    margin = max(7, int(round(min(w, h) / 60)))    # a few pixels around the face, so a collar or a hood line cannot creep onto the chin
    hard = _dilate(found, margin // 2).astype(np.float32)
    return np.maximum(_blur(hard, max(2.0, min(w, h) / 300)), hard)      # inside the margin exactly 1.0: the photo wins 100%


def _compose(person: Image.Image, res: Image.Image, mask) -> Image.Image:
    import numpy as np
    m = mask[..., None]
    out = np.asarray(res).astype(np.float32) * m + np.asarray(person).astype(np.float32) * (1.0 - m)
    return Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8))


def _restore(person: Image.Image, result: Image.Image, category: str, sr_on: bool = False) -> Image.Image:
    """The photo's pixels outside the garment, and always over the face / hair. Every step that can fail on its own is isolated."""
    w, h = person.size
    src = result
    if sr_on:
        try:
            src = _sr_up(result)   # sharper garment area; the photo pixels come back over everything else below
        except Exception as exc:   # no GPU memory, no weights file, no spandrel: a bigger picture is a bonus, not a requirement
            _log.warning("super-resolution skipped (%s); using the model picture as it is", type(exc).__name__)
            src = result
    res = src.resize((w, h), Image.LANCZOS)
    mask = _cover_mask(person, result, category)      # raises when the parser cannot name the clothing at all
    try:
        head = _head_guard(person, result)
    except Exception as exc:
        _log.warning("face place not found (%s); keeping the top of the photo instead", type(exc).__name__)
        head = _head_guard_geometric(w, h)
    mask = mask * (1.0 - head)
    return _compose(person, res, mask)


def _geometric_restore(person: Image.Image, result: Image.Image, category: str) -> Image.Image:
    """Photo pixels keep the head and everything outside the middle; the clothing band comes from the model. Used when the parser fails."""
    import numpy as np
    w, h = person.size
    res = result.resize((w, h), Image.LANCZOS)
    band = np.zeros((h, w), dtype=np.float32)
    y0, y1 = _GEOMETRIC_BAND.get(category, _GEOMETRIC_BAND["tops"])
    band[int(round(h * y0)):max(int(round(h * y0)) + 1, int(round(h * y1))), int(round(w * 0.08)):max(int(round(w * 0.08)) + 1, int(round(w * 0.92)))] = 1.0
    mask = _blur(band, max(3.0, min(w, h) / 220)) * (1.0 - _head_guard_geometric(w, h))
    return _compose(person, res, mask)


def _restore_or_result(person: Image.Image, result: Image.Image, category: str, sr_on: bool = False) -> Image.Image:
    """What the worker calls: a failure here must never hand back the model's redrawn face without a word in the log."""
    try:
        return _restore(person, result, category, sr_on)
    except Exception as exc:
        _log.warning("restore failed (%s); keeping the photo's head and background, taking the clothing from a middle band", type(exc).__name__)
    try:
        return _geometric_restore(person, result, category)
    except Exception as exc:
        _log.error("the fallback restore failed too (%s); returning the model picture unresolved", type(exc).__name__)
        return result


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
                out_img = _restore_or_result(person, out_img, category,
                                             sr_on=(opts.get("sr") or os.environ.get("VTON_SR", "1")) in ("1", "true", True))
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
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")   # the restore step says what it skipped here
    _token = a.token
    from fashn_vton import TryOnPipeline
    _pipeline = TryOnPipeline(weights_dir=a.weights_dir)
    threading.Thread(target=_worker, daemon=True).start()
    uvicorn.run(app, host=a.host, port=a.port)
