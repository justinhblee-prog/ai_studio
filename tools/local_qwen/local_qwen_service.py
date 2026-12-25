"""PC engine for the local demo: Qwen-Image-Edit-2511 (via ComfyUI) + restore step, behind the SAME job API as tools/local_vton_service.py (port 8900).
Demo / PoC only. Needs ComfyUI running on 127.0.0.1:8188 (tools/local_qwen/start_comfy.ps1) with the 2511 fp8mixed model and the Lightning 4-step LoRA.

    <python with fastapi uvicorn python-multipart requests fashn_human_parser opencv pillow numpy>
    python local_qwen_service.py [--token <secret>] [--host 127.0.0.1] [--port 8900]

API (adapter: app/providers/local_vton.py): GET /health, POST /jobs (multipart person, garment, category), GET /jobs/<id>, GET /result/<id>.png.
One picture at a time, ~1 minute each on an RTX 3070 Ti 8GB. Jobs and results live in memory only.
"""
import argparse
import hmac
import io
import os
import queue
import re
import secrets
import sys
import threading
import time
from collections import OrderedDict

import uvicorn
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_tryon_2511 as q   # graph(), upload(), PROMPT, ComfyUI address

CATEGORIES = {"tops", "bottoms", "one-pieces", "outfit", "hat", "bag", "shoes", "expression", "earrings", "necklace", "glasses", "scarf", "belt", "jewelry", "hair", "pose", "posefull"}
_NOGARMENT = {"shoes", "hat", "bag", "expression", "earrings", "necklace", "glasses", "scarf", "belt", "jewelry", "hair", "pose", "posefull"}   # one product photo, no garment region: only that accessory is taken from the answer
MAX_BYTES, MAX_PIXELS, KEEP_JOBS = 15 * 1024 * 1024, 40_000_000, 50
_ID = re.compile(r"^[0-9a-f]{32}$")
_TAIL = ("Do not add or remove any detail. Keep the person's face, hair, body shape, pose, hands, shoes and the background exactly unchanged. "
         "Photorealistic fashion e-commerce photo.")
_TAIL_OUTFIT = ("Do not add or remove any detail. Keep the person's face, hair, body shape, pose, hands and the background exactly unchanged. "
               "Keep the person's original shoes unless image 2 shows shoes. Photorealistic fashion e-commerce photo.")
PROMPTS = {
    "tops": q.PROMPT,
    "one-pieces": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a dress. Dress the person in image 1 in exactly the dress from image 2, "
                   "with the same neckline, sleeves, length, color, fabric and pattern. " + _TAIL),
    "outfit": ("Virtual try-on. Image 1 is the person. Image 2 is ONE picture that shows several separate garments side by side (for example a top and bottoms, "
               "possibly outerwear or a dress). Dress the person in image 1 in ALL the garments shown in image 2 at the same time, each worn in its natural place, "
               "with the same color, fabric, pattern, length and details as in image 2. Do not add anything that is not in image 2. If image 2 also shows shoes, a bag, a hat or other accessories, put them on the person too, worn naturally (shoes on the feet). " + _TAIL_OUTFIT),
    # Accessories (single product photo): the person keeps everything else; only the accessory is added.
    "hat": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a hat. Put exactly the hat from image 2 on the head of the person in image 1, "
            "worn naturally, with the same shape, color, fabric and details. Do not change the clothes. " + _TAIL),
    "bag": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a bag. Make the person in image 1 carry exactly the bag from image 2 naturally "
            "at a realistic everyday size (a tote or shoulder bag is about 35 to 40 cm wide, roughly as wide as the hips). If it has a long strap or long handles, wear it on one shoulder: the strap lies over the shoulder, the bag hangs at the side of the body at hip level and rests against the hip, with the arm hanging naturally beside it. If it has short handles or no strap, hold it by the handle in one hand next to the leg. The bag must not hide the face, the neck or the middle of the torso, and it keeps the same shape, color, material and details as in image 2. Do not change the clothes. " + _TAIL),
    # Facial expression: the same photo goes in twice (image 2 is only there because the graph has two inputs); only the face area is taken back from the answer
    "expression": ("Image 1 is the person. Image 2 is the same photo and can be ignored. Change ONLY the facial expression of the person in image 1. Keep exactly the same person: "
                   "same face shape, eyes, nose, hair, skin tone, makeup, clothes, accessories, pose, hands, body and background. Do not add or remove any detail. Photorealistic fashion e-commerce photo."),
    # Hair (style / colour / texture) and arm pose: the same photo goes in twice, only the hair or the arms are taken back from the answer
    "hair": ("Image 1 is the person. Image 2 is the same photo and can be ignored. Change ONLY the hair of the person in image 1 as described below. Keep exactly the same person: same face, eyes, nose, mouth, skin tone, makeup, clothes, accessories, pose, hands, body and background. Photorealistic fashion e-commerce photo."),
    "posefull": ("Image 1 is the person. Image 2 is the same photo and can be ignored. Change the whole-body pose of the person in image 1 as described below. Keep exactly the same person: same face, same hair, same body shape, the same clothes, shoes and every accessory (bag, hat, jewelry) exactly as worn now, the same plain studio background and lighting. The person stays fully visible from head to toe and about the same size in the frame. Photorealistic full-length fashion photo."),
    "pose": ("Image 1 is the person. Image 2 is the same photo and can be ignored. Change ONLY the arm pose of the person in image 1 as described below. Keep exactly the same person: same face, hair, clothes, body shape, legs, shoes and background; the head stays where it is. Photorealistic fashion e-commerce photo."),
    # Small accessories (single product photo)
    "earrings": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of earrings. Put exactly the earrings from image 2 in the ears of the person in image 1 (one on each visible ear), natural size, with the same shape, color, material and details. Do not change the clothes, hair, face or anything else. " + _TAIL),
    "necklace": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a necklace. Put exactly the necklace from image 2 around the neck of the person in image 1, hanging naturally, with the same shape, color, material and details. Do not change the clothes, hair, face or anything else. " + _TAIL),
    "glasses": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of glasses. Put exactly the glasses from image 2 on the face of the person in image 1, resting naturally on the nose and ears, with the same frame, lens color and details. Keep the head facing exactly the same direction as in image 1, looking at the camera; do not rotate or redraw the person. Do not change the clothes, hair, face shape or anything else. " + _TAIL),
    "scarf": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a scarf. Put exactly the scarf from image 2 around the neck of the person in image 1, styled naturally, with the same pattern, color and fabric. Do not change the clothes, hair, face or anything else. " + _TAIL),
    "belt": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a belt. Put exactly the belt from image 2 around the waist of the person in image 1, with the same buckle, color and material. Do not change the clothes, hair, face or anything else. " + _TAIL),
    "jewelry": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a piece of jewelry (ring, bracelet or watch). Put exactly that item from image 2 on the matching place of the person in image 1 (finger or wrist), with the same shape, color, material and details. Do not change the clothes, hair, face or anything else. " + _TAIL),
    # Shoes (single product photo): only the footwear changes; everything else stays as in image 1.
    "shoes": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a pair of shoes. Replace the shoes the person wears in image 1 with exactly the shoes from image 2, "
              "on both feet, worn naturally, with the same shape, color, material and details. Do not change the clothes. Do not add or remove any detail. "
              "Keep the person's face, hair, body shape, pose, hands and the background exactly unchanged. Photorealistic fashion e-commerce photo."),
    "bottoms": ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of bottoms (pants or skirt). Dress the person in image 1 in exactly the "
                "bottoms from image 2, with the same length, fit, color, fabric and waistband, keeping her current top. If image 2 is a skirt, completely remove the person's current pants and put on the skirt instead: the skirt must have the same silhouette and hem length as in image 2 and the person's bare legs must be visible below the hem. " + _TAIL),
}
_EXTRA = {"tops": ["arms", "hands"], "one-pieces": ["arms", "hands", "legs"], "bottoms": ["legs"], "outfit": ["arms", "hands", "legs", "feet"], "shoes": ["feet"], "hat": ["hat"], "bag": ["bag"], "expression": ["face"], "earrings": ["jewelry"], "necklace": ["jewelry"], "glasses": ["glasses"], "scarf": ["scarf"], "belt": ["belt"], "jewelry": ["jewelry", "hands"], "hair": ["hair"], "pose": ["arms", "hands"], "posefull": []}
# The site's outfit mode puts several garment pictures side by side in ONE wide picture (see site/ko/tryon-studio.html applyMod). Wider than this AND several slots = an outfit sheet.
# PR #305: a wide SINGLE garment photo (a long cardigan / coat flat-lay) must never flip to outfit by aspect alone - it used to
# drop the tops prompt, the fit_hint and the single-garment restore. Multi-garment sheets now arrive as category="outfit" (the site's
# explicit request) or, on the colour FormData path, with more than one garment slot.
OUTFIT_ASPECT = 1.5
# Opt-in only (form field fit_hint, tops only): the Qwen model pulls a cardigan / top down over the whole short skirt (cg16). This sentence was the
# one verified on the GPU (B, cropped_waist). Left out of the prompt entirely unless the caller asks for it, so the default path stays PR #301.
FIT_HINTS = {"cropped_waist": "Wear the top cropped neatly at the waist above the lower garment so the entire skirt or bottom remains fully visible and unchanged."}
MAX_EXTRA_CHARS = 240   # optional free-text addition (form field extra), trimmed to this length

_MOODS = {"calm": "a calm, relaxed neutral expression with a soft gaze", "smile": "a natural gentle smile", "serious": "a serious, focused expression with a closed mouth",
          "confident": "a confident expression with a slight smile and a direct gaze", "warm": "a warm, kind smile with soft eyes", "chic": "a cool, chic, slightly aloof expression with a closed mouth",
          "playful": "a playful, cheerful expression with a bright smile", "elegant": "an elegant, serene expression with a subtle smile", "natural": "a natural, effortless, candid expression"}

app = FastAPI(title="local-qwen-service")
_token = ""
_hp = None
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


def _set(job_id, **f):
    with _lock:
        if job_id in _jobs:
            _jobs[job_id].update(f)


_sr_model = None


def _sr_up(img: Image.Image, tile: int = 256, pad: int = 16) -> Image.Image:
    """x4 super-resolution (Real-ESRGAN x4plus via spandrel), tiled to stay within ~1GB of GPU memory. Weights: VTON_SR_WEIGHTS."""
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


def _keep_model_hair(m0, seg_p, seg_r, near, hair_id, face_id=-1, torso_id=-1, repainted=None, beside=None):
    """Take the hair the model drew when a top or a dress is replaced (see _restore).

    The parser's hair label is coarse: on the photo it also covers the old garment seen between the strands at the collar
    and the shoulder (a grey hood wedge, a white tee edge), so restoring the photo's hair there pastes those old garment
    slivers back over the new clothes and chops the hair ends.  So the whole hair the model labels is kept (not only a
    narrow seam around the garment), and so is every photo hair-label pixel the model repainted itself with the new
    garment or with bare skin.  One hair lock lying on the neck is split by the parser between hair and skin (``torso``):
    a photo skin pixel the model repainted, within reach of the hair (``beside``), is kept too.  Never the photo's face
    (eyes, nose, mouth, ears), never the model's face drawing, never the plain background or anything away from the person.
    """
    import numpy as np
    if hair_id is None or hair_id < 0:
        return m0
    keep = (seg_r == hair_id) | ((seg_p == hair_id) & (seg_r != hair_id))
    if torso_id is not None and torso_id >= 0 and repainted is not None and beside is not None:
        keep |= (seg_p == torso_id) & (seg_r == torso_id) & repainted & beside
    keep &= near & (seg_p != 0) & (seg_r != 0)
    if face_id is not None and face_id >= 0:
        keep &= (seg_p != face_id) & (seg_r != face_id)
    return np.maximum(m0, keep.astype(m0.dtype))


def _restore(person: Image.Image, result: Image.Image, category: str, slots: str = "", props: str = "", sr_on: bool = False) -> Image.Image:
    """Original pixels everywhere except the garment area, plus low-frequency colour harmonisation (same as restore_q2.py)."""
    import cv2
    import numpy as np
    from fashn_human_parser import BODY_COVERAGE_TO_LABELS, CATEGORY_TO_BODY_COVERAGE, LABELS_TO_IDS
    w, h = person.size
    res = result.convert("RGB").resize((w, h), Image.LANCZOS)
    cats = ["tops", "bottoms", "one-pieces"] if category == "outfit" else ([] if category in _NOGARMENT else [category])
    sl = {x.strip() for x in (slots or "").split(",") if x.strip()}
    extra_keys = list(_EXTRA[category])
    if category == "outfit" and sl:   # only replace the kinds of garment the user actually picked; keep the rest of the person untouched
        cats = [c for c, k in (("tops", "top"), ("bottoms", "bot"), ("one-pieces", "dress")) if k in sl]
        extra_keys = (["arms", "hands"] if ("top" in sl or "dress" in sl) else []) + (["legs"] if ("bot" in sl or "dress" in sl) else []) + ["feet"]
    # accessories the user picked (hat, bag, belt, scarf, glasses, jewelry): replace those regions too, otherwise the original photo's pixels erase them
    extra_keys += [x.strip() for x in (props or "").split(",") if x.strip() in ("hat", "bag", "belt", "scarf", "glasses", "jewelry") and x.strip() not in extra_keys]
    names = [n for c in cats for n in BODY_COVERAGE_TO_LABELS[CATEGORY_TO_BODY_COVERAGE[c]]]
    names += [n for n in extra_keys if n not in names]
    ids = [LABELS_TO_IDS[n] for n in names if n in LABELS_TO_IDS]

    _segs = {}

    def seg_of(img):
        if id(img) not in _segs:
            seg = np.asarray(_hp.predict(img))
            if seg.shape != (h, w):
                seg = cv2.resize(seg.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
            _segs[id(img)] = seg
        return _segs[id(img)]

    def parse(img):
        return np.isin(seg_of(img), ids)

    pa, ra = np.asarray(person).astype(np.float32), np.asarray(res).astype(np.float32)
    # Only touch pixels near the person: the model sometimes draws the garment picture itself into the result (outfit sheets), and the parser would
    # take that flat garment for clothing. Label 0 = background.
    seg_p = np.asarray(_hp.predict(person))
    if seg_p.shape != (h, w):
        seg_p = cv2.resize(seg_p.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    nk = 301 if category == "pose" else (151 if category in ("hat", "bag", "hair", "tops", "one-pieces", "outfit") else 61)   # a bent arm reaches far beyond the old silhouette   # outerwear (a puffer sleeve) sticks out beyond the slim arm silhouette
    near = cv2.dilate((seg_p != 0).astype(np.uint8), np.ones((nk, nk), np.uint8)).astype(bool)
    m0 = ((parse(person) | parse(res)) & near).astype(np.uint8)
    if category in ("bottoms", "one-pieces", "outfit", "shoes", "earrings", "necklace", "jewelry", "hair", "pose"):
        # old trousers leave thin unlabeled edge lines next to the legs when the new garment is shorter/narrower: widen the replaced area
        _dk = 25 if category in ("hair", "pose") else 17
        m0 = (cv2.dilate(m0, np.ones((_dk, _dk), np.uint8)).astype(bool) & near).astype(np.uint8)
    if category == "bag":   # the strap lies over the shirt / shoulder and is labelled as clothes: add the pixels that really changed and connect to the bag
        try:
            _ds = cv2.GaussianBlur(np.abs(pa - ra).sum(axis=2).astype(np.float32), (0, 0), 2)
            _cand = cv2.morphologyEx(((_ds > 80) & near).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            _n, _lab = cv2.connectedComponents(_cand)
            _seed = cv2.dilate(m0, np.ones((41, 41), np.uint8)) > 0
            _add = np.zeros((h, w), np.uint8)
            for _k in range(1, _n):
                _comp = _lab == _k
                if (_comp & _seed).any() and _comp.sum() < 0.10 * w * h:
                    _add[_comp] = 1
            m0 = np.maximum(m0, cv2.dilate(_add, np.ones((9, 9), np.uint8)))
        except Exception as e:
            print(f"[bag diff] skipped: {e}", flush=True)
    if category == "hair":   # the new hair must not repaint the face: keep the original eyes, nose, mouth and cheeks
        try:
            _fc = (seg_p == LABELS_TO_IDS.get("face", -1))
            _fy, _fx = np.where(_fc)
            if len(_fy):
                _f0, _f1 = int(_fy.min()), int(_fy.max())
                _low = np.zeros((h, w), np.uint8)
                _low[int(_f0 + 0.28 * (_f1 - _f0)):, :] = 1
                _keep = cv2.erode((_fc.astype(np.uint8) * _low), np.ones((7, 7), np.uint8)) > 0
                m0[_keep] = 0
        except Exception as e:
            print(f"[face keep] skipped: {e}", flush=True)
    if category in ("earrings", "necklace", "jewelry", "glasses"):   # keep only what lies where this accessory can be (sunglasses were landing on the hips)
        try:
            _head = np.isin(seg_p, [LABELS_TO_IDS.get("face", -1), LABELS_TO_IDS.get("hair", -1)])
            _ys, _xs = np.where(_head)
            if len(_ys):
                _bx0, _bx1, _by0, _by1 = _xs.min(), _xs.max(), _ys.min(), _ys.max()
                _mx, _my = int(0.12 * (_bx1 - _bx0)), int(0.10 * (_by1 - _by0))
                _band = np.zeros((h, w), np.uint8)
                if category in ("earrings", "glasses"):
                    _band[max(0, _by0 - _my):min(h, _by1 + _my), max(0, _bx0 - _mx):min(w, _bx1 + _mx)] = 1
                elif category == "jewelry":   # ring / watch: only around the real hands
                    _hd = np.isin(seg_p, [LABELS_TO_IDS.get("hands", -1)]).astype(np.uint8)
                    _band = (cv2.dilate(_hd, np.ones((41, 41), np.uint8)) > 0).astype(np.uint8)
                else:
                    _band[min(h - 1, _by1 - _my):min(h, _by1 + int(2.2 * (_by1 - _by0))), :] = 1
                m0 = (m0 * _band).astype(np.uint8)   # keep only what lies where this accessory can be
                if category == "jewelry" and m0.sum() > 0.004 * w * h:   # too big for a ring / watch: a drawn hand, keep the photo
                    m0[:] = 0
        except Exception as e:
            print(f"[band] skipped: {e}", flush=True)
    if category in ("earrings", "necklace") and m0.sum() < 0.0004 * w * h:   # tiny accessory: parser found (almost) nothing (no diff fallback for glasses / ring / watch)
        try:
            seg_r0 = seg_of(res)
            dsum = np.abs(pa - ra).sum(axis=2)
            dsum = cv2.GaussianBlur(dsum.astype(np.float32), (0, 0), 2)
            band = np.zeros((h, w), bool)
            head = np.isin(seg_p, [LABELS_TO_IDS.get("face", -1), LABELS_TO_IDS.get("hair", -1)])
            ys_h, xs_h = np.where(head)
            if len(ys_h):
                hx0, hx1, hy0, hy1 = xs_h.min(), xs_h.max(), ys_h.min(), ys_h.max()
                mx, my = int(0.12 * (hx1 - hx0)), int(0.10 * (hy1 - hy0))
                if category == "earrings" or category == "glasses":   # ears / eyes: the head box
                    band[max(0, hy0 - my):min(h, hy1 + my), max(0, hx0 - mx):min(w, hx1 + mx)] = True
                else:   # necklace / ring / watch: below the chin down to the hips
                    band[min(h - 1, hy1 - my):min(h, hy1 + int(2.2 * (hy1 - hy0))), :] = True
            cand = ((dsum > 90) & band).astype(np.uint8)
            cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            if cand.sum() > 0.006 * w * h:   # a big changed area is a bad drawing, not an earring: keep the photo
                cand[:] = 0
            m0 = np.maximum(m0, cv2.dilate(cand, np.ones((9, 9), np.uint8)))   # tiny accessory: changed pixels near the body part
        except Exception as e:
            print(f"[tiny] skipped: {e}", flush=True)
    if category in ("tops", "one-pieces", "outfit") and (category != "outfit" or not sl or {"top", "dress"} & sl):
        # Keep the whole hair the model drew when a top (or a dress) is replaced; an outfit of bottoms only leaves the hair alone.
        try:
            _hid, _fid, _tid = (LABELS_TO_IDS.get(n, -1) for n in ("hair", "face", "torso"))
            _sr = seg_of(res)
            _seed = ((seg_p == _hid) | (_sr == _hid)).astype(np.uint8)
            _beside = cv2.dilate(_seed, np.ones((81, 81), np.uint8)).astype(bool)   # ~4% of the width: the neck / shoulder around the hair
            _repainted = np.abs(pa - ra).sum(axis=2) > 60   # the model visibly drew something else there
            m0 = _keep_model_hair(m0, seg_p, _sr, near, _hid, _fid, _tid, _repainted, _beside)
        except Exception as e:
            print(f"[hair seam] skipped: {e}", flush=True)
    if sr_on and result.width < w * 0.95:   # sr crop: the model answers at ~1 megapixel; sharpen x4 only the box that is taken from it, not the whole picture
        try:
            ys, xs = np.where(m0 > 0)
            if len(ys):
                x0, x1 = max(0, int(xs.min()) - 24), min(w, int(xs.max()) + 25)
                y0, y1 = max(0, int(ys.min()) - 24), min(h, int(ys.max()) + 25)
                sx, sy = result.width / w, result.height / h
                crop = result.convert("RGB").crop((int(x0 * sx), int(y0 * sy), min(result.width, int(x1 * sx) + 1), min(result.height, int(y1 * sy) + 1)))
                res.paste(_sr_up(crop).resize((x1 - x0, y1 - y0), Image.LANCZOS), (x0, y0))
                ra = np.asarray(res).astype(np.float32)
        except Exception as e:   # no spandrel / weights / GPU memory: keep the plain resize
            print(f"[sr] skipped: {e}", flush=True)
    far = 1 - cv2.dilate(m0, np.ones((41, 41), np.uint8)).astype(np.float32)
    # pixels the engine really changed (the new garment reaching outside the old silhouette) are not background tone drift: they must not feed the low-frequency bias
    far = far * (np.abs(pa - ra).sum(axis=2) < 45).astype(np.float32)
    s = 40
    num = cv2.GaussianBlur((pa - ra) * far[..., None], (0, 0), s)
    den = cv2.GaussianBlur(far, (0, 0), s)[..., None] + 1e-4
    ra2 = np.clip(ra + np.clip(num / den, -12, 12) * np.clip(den * 4, 0, 1), 0, 255)
    try:   # halo fix: the model redraws the background a little lighter/darker than the photo; that showed as a pale outline around the new clothes
        seg_r = seg_of(res)
        bgb = ((seg_p == 0) & (seg_r == 0)).astype(np.float32)
        cb = cv2.GaussianBlur((pa - ra) * bgb[..., None], (0, 0), 10) / (cv2.GaussianBlur(bgb, (0, 0), 10)[..., None] + 1e-4)
        ra_bg = np.clip(ra + np.clip(cb, -40, 40), 0, 255)
        bgmed = cv2.medianBlur(pa.astype(np.uint8), 31).astype(np.float32)   # ~ the plain background colour around each pixel
        keep = (seg_p == 0) & (np.abs(pa - bgmed).sum(axis=2) < 45)         # background that really is plain: thin bright fringe lines of the old clothes are not
        repl = np.where(keep[..., None], pa, ra_bg)
        _sf = (seg_r == 0) & (np.abs(pa - ra).sum(axis=2) < 60)   # a part the parser missed but the engine clearly redrew (a wider sleeve) is kept as drawn
        ra2 = np.where(_sf[..., None], repl, ra2)
    except Exception as e:   # never lose the result because of the extra step
        print(f"[halo] skipped: {e}", flush=True)
    m = cv2.GaussianBlur(m0.astype(np.float32), (0, 0), 1.5)[..., None]
    return Image.fromarray(np.clip(ra2 * m + pa * (1 - m) + 0.5, 0, 255).astype(np.uint8))


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _cname(rgb):
    """Coarse colour word so the model gets words as well as numbers."""
    import colorsys
    h, l, sa = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    if l < 0.12:
        return "black"
    if l > 0.92:
        return "white"
    if sa < 0.12:
        return "gray" if l < 0.75 else "light gray"
    hue = h * 360
    n = "red" if hue < 15 or hue >= 345 else "orange" if hue < 40 else "yellow" if hue < 65 else "green" if hue < 165 else "cyan" if hue < 200 else "blue" if hue < 255 else "purple" if hue < 290 else "pink" if hue < 345 else "red"
    return ("dark " if l < 0.3 else "light " if l > 0.7 else "") + n


def _color_extra(hexv: str, target: str, names: str) -> str:
    rgb = tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))
    cn = _cname(rgb)
    what = (names.strip() or "shoes, bag, hat and other accessories") if target == "props" else "the garment"
    return (f" Color change: make {what} {cn}, exact color {hexv.upper()} (RGB {rgb[0]}, {rgb[1]}, {rgb[2]}), instead of the color in the product photo."
            " Keep the fabric texture, folds, highlights and shadows realistic; do not change the shape, and do not recolor anything else.")


def _recolor(person, out, category: str, hexv: str, hex2: str = "", direction: str = "v"):
    """Exact colour match on the garment area: keep the lightness pattern (folds/shadows), move the hue/chroma to the target. Only when the model missed the colour."""
    import cv2
    import numpy as np
    from fashn_human_parser import BODY_COVERAGE_TO_LABELS, CATEGORY_TO_BODY_COVERAGE, LABELS_TO_IDS
    w, h = out.size
    cats = ["tops", "bottoms", "one-pieces"] if category == "outfit" else [category]
    names = [n for c in cats for n in BODY_COVERAGE_TO_LABELS[CATEGORY_TO_BODY_COVERAGE[c]]]
    ids = [LABELS_TO_IDS[n] for n in names if n in LABELS_TO_IDS]
    seg = np.asarray(_hp.predict(out))
    if seg.shape != (h, w):
        seg = cv2.resize(seg.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    m = np.isin(seg, ids)
    if m.sum() < 500:
        return out
    arr = np.asarray(out.convert("RGB"))
    lab = cv2.cvtColor(arr, cv2.COLOR_RGB2LAB).astype(np.float32)
    t = cv2.cvtColor(np.uint8([[[int(hexv[1:3], 16), int(hexv[3:5], 16), int(hexv[5:7], 16)]]]), cv2.COLOR_RGB2LAB).astype(np.float32)[0, 0]
    # never touch the model: shrink the garment mask a little and, near its edge, drop pixels that look like
    # skin / hair / background (parser slips on strands of hair, neck, arms) instead of fabric
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    m_in = cv2.erode(m.astype(np.uint8), k3, iterations=1).astype(bool)
    k9 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    core = cv2.erode(m.astype(np.uint8), k9, iterations=1).astype(bool)
    band = m_in & ~core
    other_ids = [LABELS_TO_IDS[n] for n in LABELS_TO_IDS if n not in names and n not in ("background",)]
    oth = np.isin(seg, other_ids) | (seg == LABELS_TO_IDS.get("background", -1))
    if core.sum() > 300 and oth.sum() > 300 and band.any():
        g_med = np.median(lab[core].reshape(-1, 3), axis=0)
        o_med = np.median(lab[oth].reshape(-1, 3), axis=0)
        d_g = np.linalg.norm(lab - g_med, axis=2)
        d_o = np.linalg.norm(lab - o_med, axis=2)
        m_in = m_in & ~(band & (d_o < d_g * 0.8))
    m = m_in
    if m.sum() < 500:
        return out
    cur = lab[m].mean(axis=0)
    if hex2:
        # gradient: the target colour changes with the position inside the garment area (top->bottom, left->right or diagonal)
        t2 = cv2.cvtColor(np.uint8([[[int(hex2[1:3], 16), int(hex2[3:5], 16), int(hex2[5:7], 16)]]]), cv2.COLOR_RGB2LAB).astype(np.float32)[0, 0]
        ys, xs = np.nonzero(m)
        y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
        gy = np.clip((np.arange(h, dtype=np.float32)[:, None] - y0) / max(1, y1 - y0), 0, 1) * np.ones((1, w), np.float32)
        gx = np.clip((np.arange(w, dtype=np.float32)[None, :] - x0) / max(1, x1 - x0), 0, 1) * np.ones((h, 1), np.float32)
        g = gy if direction == "v" else gx if direction == "h" else (gx + gy) / 2
        g = cv2.GaussianBlur(g, (0, 0), 3)[..., None]
        tt = t[None, None, :] * (1 - g) + t2[None, None, :] * g
    else:
        dE = float(np.hypot(cur[1] - t[1], cur[2] - t[2]) + abs(cur[0] - t[0]) * 0.5)
        if dE < 14:
            return out   # the model already got it close enough
        tt = np.broadcast_to(t[None, None, :], lab.shape)
    new = lab.copy()
    spread = 0.35   # keep a little of the original chroma variation so it does not look flat
    # lightness: move the garment mean fully to the target and compress the old shading a bit, so a black/very dark
    # garment can still become a bright colour (before, dark sleeves/collars stayed black)
    new[..., 0] = np.where(m, np.clip(tt[..., 0] + (lab[..., 0] - cur[0]) * 0.7, 0, 255), lab[..., 0])
    new[..., 1] = np.where(m, tt[..., 1] + (lab[..., 1] - cur[1]) * spread, lab[..., 1])
    new[..., 2] = np.where(m, tt[..., 2] + (lab[..., 2] - cur[2]) * spread, lab[..., 2])
    res = cv2.cvtColor(np.clip(new, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)
    soft = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 0.9)[..., None]
    return Image.fromarray(np.clip(res * soft + arr.astype(np.float32) * (1 - soft) + 0.5, 0, 255).astype(np.uint8))


def _parse_items(raw: str):
    import json
    try:
        data = json.loads(raw) if raw else []
    except ValueError:
        return []
    out = []
    for it in data[:12] if isinstance(data, list) else []:
        if not isinstance(it, dict):
            continue
        nm, hx = str(it.get("name", ""))[:60], str(it.get("hex") or it.get("color") or "")
        hx2, dr = str(it.get("hex2") or ""), str(it.get("dir") or "v")
        if _HEX.match(hx) and nm:
            out.append({"name": nm, "hex": hx, "hex2": hx2 if _HEX.match(hx2) else "", "dir": dr if dr in ("v", "h", "d") else "v",
                        "kind": "prop" if it.get("kind") == "prop" else "garment"})
    return out


def _rgbt(hx):
    return tuple(int(hx[i:i + 2], 16) for i in (1, 3, 5))


def _items_extra(items) -> str:
    parts = []
    where = {"v": ("top", "bottom"), "h": ("left", "right"), "d": ("upper-left", "lower-right")}
    for it in items:
        a = _rgbt(it["hex"])
        what = f"the {it['name']} ({'accessory' if it['kind'] == 'prop' else 'garment'})"
        if it["hex2"]:
            b = _rgbt(it["hex2"])
            w1, w2 = where[it["dir"]]
            parts.append(f"{what} must have a smooth color gradient from {_cname(a)} (exact {it['hex'].upper()}) at the {w1} to {_cname(b)} (exact {it['hex2'].upper()}) at the {w2}")
        else:
            parts.append(f"{what} must be {_cname(a)}, exact color {it['hex'].upper()} (RGB {a[0]}, {a[1]}, {a[2]})")
    return (" Per-item color changes: " + "; ".join(parts) + ". Keep each item's fabric texture, folds, highlights and shadows realistic; do not change shapes, and do not recolor anything else.") if parts else ""


_LAST_ENG = [None]


def _use(engine_url: str):
    """Two ComfyUI instances (fp8 + INT4) share one 8GB GPU: unload the other one before running so they do not fight over VRAM/RAM."""
    i4 = os.environ.get("VTON_INT4_URL", "").strip()
    if not i4 or _LAST_ENG[0] == engine_url:
        return
    import requests
    other = q.B if engine_url == i4 else i4
    try:
        requests.post(other + "/free", json={"unload_models": True, "free_memory": True}, timeout=30)
    except Exception:
        pass
    _LAST_ENG[0] = engine_url


def _up(base, path):
    import requests, uuid
    with open(path, "rb") as f:
        return requests.post(base + "/upload/image", files={"image": (uuid.uuid4().hex[:8] + ".png", f, "image/png")}, data={"overwrite": "true"}, timeout=60).json()["name"]


def _is_outfit_sheet(opts: dict, garment: Image.Image) -> bool:
    """True only for a multi-garment sheet request that also has the wide sheet shape: several garment slots AND aspect > OUTFIT_ASPECT."""
    slots = {s.strip() for s in str(opts.get("slots") or "").split(",") if s.strip()}
    return len(slots) > 1 and garment.width / max(1, garment.height) > OUTFIT_ASPECT


def _prompt_tail(category: str, fit_hint: str = "", extra: str = "") -> str:
    """Opt-in text appended after the category prompt. Empty ("") for the default request: the prompt is then exactly the PR #301 one."""
    add = ""
    hint = FIT_HINTS.get((fit_hint or "").strip())
    if hint and category == "tops":
        add += " " + hint
    free = (extra or "").strip()[:MAX_EXTRA_CHARS]
    if free:
        add += " " + free
    return add


def _glasses_crop(person: Image.Image, garment: Image.Image, seed: int, steps: int, extra: str) -> Image.Image:
    """Glasses on a full-body picture are a few dozen pixels wide and the model skips them: edit a crop of the head instead and put only the glasses back."""
    import cv2
    import numpy as np
    from fashn_human_parser import LABELS_TO_IDS
    w, h = person.size
    seg = np.asarray(_hp.predict(person))
    if seg.shape != (h, w):
        seg = cv2.resize(seg.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    head = np.isin(seg, [LABELS_TO_IDS.get("face", -1), LABELS_TO_IDS.get("hair", -1)])
    ys, xs = np.where(head)
    if not len(ys):
        return person
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    side = int(max(xs.max() - xs.min(), ys.max() - ys.min()) * 1.7)
    x0, y0 = int(max(0, min(w - side, cx - side / 2))), int(max(0, min(h - side, cy - side / 2)))
    box = (x0, y0, min(w, x0 + side), min(h, y0 + side))
    crop = person.crop(box)
    res = _comfy(crop, garment, "glasses", seed, steps, extra).convert("RGB").resize(crop.size, Image.LANCZOS)
    sr = np.asarray(_hp.predict(res))
    if sr.shape != (crop.size[1], crop.size[0]):
        sr = cv2.resize(sr.astype(np.uint8), crop.size, interpolation=cv2.INTER_NEAREST)
    gl = (sr == LABELS_TO_IDS.get("glasses", -1)).astype(np.uint8)
    if gl.sum() < 0.0008 * gl.size or gl.sum() > 0.06 * gl.size:   # nothing, or a blob that is not a pair of glasses: keep the photo
        print(f"[glasses] not applied (area {int(gl.sum())})", flush=True)
        return person
    m = cv2.GaussianBlur(cv2.dilate(gl, np.ones((7, 7), np.uint8)).astype(np.float32), (0, 0), 1.2)[..., None]
    a = np.asarray(crop).astype(np.float32); b = np.asarray(res).astype(np.float32)
    merged = Image.fromarray(np.clip(b * m + a * (1 - m) + 0.5, 0, 255).astype(np.uint8))
    out = person.convert("RGB").copy()
    out.paste(merged, box[:2])
    return out


def _comfy(person: Image.Image, garment: Image.Image, category: str, seed: int, steps: int, extra: str = "") -> Image.Image:
    import tempfile
    import time
    import requests
    d = tempfile.mkdtemp(prefix="qsvc_")
    pp, gp = os.path.join(d, "p.png"), os.path.join(d, "g.png")
    person.save(pp)
    garment.save(gp)
    pn, gn = q.upload(pp), q.upload(gp)
    g = q.graph(pn, gn, seed=seed, steps=steps, prompt=PROMPTS[category] + extra, megapix=float(os.environ.get("VTON_PMP", "1.0")), gmp=float(os.environ.get("VTON_GMP", "1.0")))
    B = q.B
    i4 = os.environ.get("VTON_INT4_URL", "").strip()
    if i4:
        try:
            requests.get(i4 + "/system_stats", timeout=3)
        except Exception:
            i4 = ""   # INT4 engine not running -> fall back to the fp8 engine
    _use(i4 or q.B)   # opt-in: separate ComfyUI with Nunchaku (Apache-2.0) INT4 Qwen-Image-Edit 2509 r32 lightning
    if i4:
        B = i4
        pn, gn = _up(B, pp), _up(B, gp)
        g["4"]["inputs"]["image"], g["5"]["inputs"]["image"] = pn, gn
        g["1"] = {"class_type": "NunchakuQwenImageDiTLoader", "inputs": {"model_name": os.environ.get("VTON_INT4_MODEL", "svdq-int4_r32-qwen-image-edit-2509-lightning-4steps-251115.safetensors"), "cpu_offload": "auto", "num_blocks_on_gpu": int(os.environ.get("VTON_INT4_BLOCKS", "20"))}}
        g["14"]["inputs"]["model"] = ["1", 0]
        del g["13"]
    r = requests.post(B + "/prompt", json={"prompt": g}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError("comfy_rejected")
    pid, t0 = r.json()["prompt_id"], time.time()
    while time.time() - t0 < 1500:
        h = requests.get(f"{B}/history/{pid}", timeout=30).json()
        if pid in h:
            if h[pid]["status"].get("status_str") == "error":
                raise RuntimeError("comfy_error")
            img = h[pid]["outputs"]["17"]["images"][0]
            return Image.open(io.BytesIO(requests.get(B + "/view", params=img, timeout=60).content)).convert("RGB")
        time.sleep(2)
    raise RuntimeError("timeout")


ANGLES = {   # Qwen-Image-Edit-2511 Multiple-Angles LoRA (fal, Apache-2.0) prompt format: <sks> [azimuth] [elevation] [distance]
    "right45": "<sks> front-right quarter view eye-level shot medium shot",
    "right": "<sks> right side view eye-level shot medium shot",
    "backright": "<sks> back-right quarter view eye-level shot medium shot",
    "back": "<sks> back view eye-level shot medium shot",
    "left": "<sks> left side view eye-level shot medium shot",
    "left45": "<sks> front-left quarter view eye-level shot medium shot",
    "backleft": "<sks> back-left quarter view eye-level shot medium shot",
}


def _angle_graph(name: str, prompt: str, seed: int):
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "qwen_image_edit_2511_fp8mixed.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
        "4": {"class_type": "LoadImage", "inputs": {"image": name}},
        "6": {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["4", 0], "upscale_method": "lanczos", "megapixels": 1.0, "resolution_steps": 16}},
        "10": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "prompt": prompt, "vae": ["3", 0], "image1": ["6", 0]}},
        "11": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "prompt": "", "vae": ["3", 0], "image1": ["6", 0]}},
        "12": {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["3", 0]}},
        "13": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", "strength_model": 1.0}},
        "18": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["13", 0], "lora_name": "qwen-image-edit-2511-multiple-angles-lora.safetensors", "strength_model": 0.9}},
        "14": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["18", 0], "shift": 3.0}},
        "15": {"class_type": "KSampler", "inputs": {"model": ["14", 0], "positive": ["10", 0], "negative": ["11", 0], "latent_image": ["12", 0],
                                                    "seed": seed, "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "16": {"class_type": "VAEDecode", "inputs": {"samples": ["15", 0], "vae": ["3", 0]}},
        "17": {"class_type": "SaveImage", "inputs": {"images": ["16", 0], "filename_prefix": "angle"}},
    }


def _comfy_angle(image: Image.Image, key: str, seed: int) -> Image.Image:
    import tempfile
    import requests
    d = tempfile.mkdtemp(prefix="qsvc_a_")
    pp = os.path.join(d, "a.png")
    image.save(pp)
    nm = q.upload(pp)
    _use(q.B)
    r = requests.post(q.B + "/prompt", json={"prompt": _angle_graph(nm, ANGLES[key], seed)}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError("comfy_rejected")
    pid, t0 = r.json()["prompt_id"], time.time()
    while time.time() - t0 < 900:
        h = requests.get(f"{q.B}/history/{pid}", timeout=30).json()
        if pid in h:
            if h[pid]["status"].get("status_str") == "error":
                raise RuntimeError("comfy_error")
            img = h[pid]["outputs"]["17"]["images"][0]
            return Image.open(io.BytesIO(requests.get(q.B + "/view", params=img, timeout=60).content)).convert("RGB")
        time.sleep(2)
    raise RuntimeError("timeout")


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
            if category == "angle":
                out = _comfy_angle(person, opts["angle"], int(opts.get("seed") or 7))
                buf = io.BytesIO()
                out.save(buf, format="PNG")
                with _lock:
                    _results[job_id] = buf.getvalue()
                _set(job_id, status="succeeded")
                continue
            if category != "outfit" and _is_outfit_sheet(opts, garment):
                category = "outfit"
            _t0 = time.time()
            _hx = opts.get("color") or ""
            _extra = _color_extra(_hx, opts.get("color_target") or "garment", opts.get("color_names") or "") if _hx else ""
            if category in ("hair", "pose", "posefull"):
                _extra = " " + ("The new hair: " if category == "hair" else "The new pose: ") + (opts.get("desc") or "").strip()[:300] + "."
            if category == "expression":
                _extra = " The new expression: " + _MOODS.get((opts.get("mood") or "").strip().lower(), _MOODS["natural"]) + "."
            _hx2, _dr = "", "v"
            _items = _parse_items(opts.get("color_items") or "")
            if _items:
                _extra += _items_extra(_items)
                _g = [i for i in _items if i["kind"] == "garment"]
                if not _hx and len(_g) == 1 and category != "outfit":
                    _hx, _hx2, _dr = _g[0]["hex"], _g[0]["hex2"], _g[0]["dir"]
                    opts = dict(opts, color_target="garment")
            _extra += _prompt_tail(category, opts.get("fit_hint") or "", opts.get("extra") or "")
            if category == "glasses":
                out = _glasses_crop(person, garment, int(opts.get("seed") or os.environ.get("VTON_SEED", "42")), int(opts.get("steps") or 4), _extra)
            else:
                out = _comfy(person, garment, category, int(opts.get("seed") or os.environ.get("VTON_SEED", "42")), int(opts.get("steps") or 4), _extra)
            _t1 = time.time()
            if category not in ("glasses", "posefull") and (opts.get("restore") or os.environ.get("VTON_RESTORE", "1")) in ("1", "true"):
                try:
                    out = _restore(person, out, category, opts.get("slots") or "", opts.get("props") or "", (opts.get("sr") or "1").lower() not in ("0", "false", "off"))
                except Exception:   # never lose the result because of the extra step
                    out = out.resize(person.size, Image.LANCZOS)
            if _hx and (opts.get("color_target") or "garment") == "garment":
                try:
                    out = _recolor(person, out, category, _hx, _hx2, _dr)
                except Exception:
                    pass
            if opts.get("bg_color"):
                try:
                    out = _solid_bg(out, opts["bg_color"])
                except Exception:   # keep the try-on result if the matte step is unavailable
                    pass
            try:   # sharper zoom: library photos are often only ~768x1024; give the result at least `up` px on the long side (Real-ESRGAN x4, then down to the target)
                _up = int(opts.get("up") or os.environ.get("VTON_UP", "2048") or 0)   # default 2048 px on the long side; VTON_UP=0 turns it off
                if _up and category != "angle" and max(out.size) < _up:
                    _k = _up / max(out.size)
                    out = _sr_up(out.convert("RGB")).resize((round(out.width * _k), round(out.height * _k)), Image.LANCZOS)
            except Exception as e:   # never lose the result because of the extra step
                print(f"[up] skipped: {e}", flush=True)
            print(f"[timing] job={job_id[:8]} cat={category} comfy={_t1-_t0:.1f}s restore={time.time()-_t1:.1f}s", flush=True)
            buf = io.BytesIO()
            out.save(buf, format="PNG")
            with _lock:
                _results[job_id] = buf.getvalue()
            _set(job_id, status="succeeded")
        except Exception as exc:   # the type name only: no details leave this machine
            _set(job_id, status="failed", error=type(exc).__name__)
        finally:
            _evict()


_U2 = None
_U2_PATH = os.environ.get("VTON_U2NET", os.path.join(os.path.expanduser("~"), ".u2net", "u2net.onnx"))   # U2-Net (Apache-2.0) person matte, CPU, ~0.3 s


def _solid_bg(im: Image.Image, hexc: str) -> Image.Image:
    """Replace the background with a plain colour (exact #RRGGBB): U2-Net matte -> composite. Never raises into the job."""
    global _U2
    import numpy as np
    import onnxruntime as ort
    from PIL import ImageFilter
    if _U2 is None:
        _U2 = ort.InferenceSession(_U2_PATH, providers=["CPUExecutionProvider"])
    im = im.convert("RGB")
    w, h = im.size
    x = np.asarray(im.resize((320, 320), Image.BILINEAR), dtype=np.float32) / 255.0
    x = ((x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None].astype(np.float32)
    y = _U2.run(None, {_U2.get_inputs()[0].name: x})[0][0, 0]
    y = (y - y.min()) / (y.max() - y.min() + 1e-8)
    a = Image.fromarray((y * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    a = a.point(lambda v: 0 if v < 40 else (255 if v > 215 else int((v - 40) * 255 / 175))).filter(ImageFilter.GaussianBlur(1.2))
    c = tuple(int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return Image.composite(im, Image.new("RGB", im.size, c), a)


@app.get("/health")
def health():
    return {"ok": True, "model_loaded": _hp is not None, "engine": "qwen-image-edit-2511"}


@app.post("/jobs")
def create_job(person: UploadFile = File(...), garment: UploadFile = File(...), category: str = Form(...),
               steps: str = Form(""), guidance: str = Form(""), segfree: str = Form(""), gtype: str = Form(""), noprep: str = Form(""),
               seed: str = Form(""), restore: str = Form(""), sr: str = Form(""), color: str = Form(""), color_target: str = Form(""), color_names: str = Form(""), color_items: str = Form(""), slots: str = Form(""), props: str = Form(""), mood: str = Form(""), desc: str = Form(""), up: str = Form(""), bg_color: str = Form(""), fit_hint: str = Form(""), extra: str = Form(""), x_local_token: str | None = Header(default=None)):
    _auth(x_local_token)
    if category not in CATEGORIES:
        raise HTTPException(422, f"category must be one of {sorted(CATEGORIES)}")
    fit_hint = fit_hint.strip()
    if fit_hint and fit_hint not in FIT_HINTS:
        raise HTTPException(422, f"fit_hint must be one of {sorted(FIT_HINTS)}")
    if color and not _HEX.match(color):
        raise HTTPException(422, "color must be #RRGGBB")
    if bg_color and not _HEX.match(bg_color):
        raise HTTPException(422, "bg_color must be #RRGGBB")
    p, g = _load(person, "person"), _load(garment, "garment")
    job_id = secrets.token_hex(16)
    with _lock:
        _jobs[job_id] = {"status": "queued", "error": None}
    opts = {"steps": steps, "seed": seed, "restore": restore, "color": color, "color_target": color_target, "color_names": color_names[:120], "color_items": color_items[:2000], "slots": slots[:40], "props": props[:60], "bg_color": bg_color, "sr": sr, "mood": mood[:20], "desc": desc[:300], "up": up[:6]}
    if fit_hint:   # only when asked for: the default job options stay exactly the PR #301 ones
        opts["fit_hint"] = fit_hint[:40]
    if extra.strip():
        opts["extra"] = extra.strip()[:MAX_EXTRA_CHARS]
    try:
        _queue.put_nowait((job_id, p, g, category, opts))
    except queue.Full:
        with _lock:
            _jobs.pop(job_id, None)
        raise HTTPException(429, "busy, try again later")
    return {"id": job_id}


@app.post("/angle")
def create_angle(image: UploadFile = File(...), angle: str = Form(...), seed: str = Form(""), x_local_token: str | None = Header(default=None)):
    _auth(x_local_token)
    if angle not in ANGLES:
        raise HTTPException(422, f"angle must be one of {sorted(ANGLES)}")
    im = _load(image, "image")
    job_id = secrets.token_hex(16)
    with _lock:
        _jobs[job_id] = {"status": "queued", "error": None}
    try:
        _queue.put_nowait((job_id, im, im, "angle", {"angle": angle, "seed": seed}))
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
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8900)
    ap.add_argument("--token", default=os.environ.get("VTON_SERVICE_TOKEN", ""))
    a = ap.parse_args()
    _token = a.token
    from fashn_human_parser import FashnHumanParser
    _hp = FashnHumanParser(device="cpu")
    threading.Thread(target=_worker, daemon=True).start()
    uvicorn.run(app, host=a.host, port=a.port)
