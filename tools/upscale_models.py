"""Make 2x super-resolved copies of the full-size library model pictures (demo only).

The default library pictures are 960x1280, so they turn blurry when the page zooms in (up to 600 %).
This script runs Real-ESRGAN x4plus (same weights and tiling as the try-on engine) on every `full:` model picture named in
site/assets/lib.js and writes a 1920x2560 copy to site/_blob_hires/<id>.webp. tools/run_demo.py serves that copy for the
full-size picture and keeps the 960 px file for thumbnails. Re-run it after new library pictures are added.

  python tools/upscale_models.py        (needs torch + spandrel + a CUDA GPU; weights: VTON_SR_WEIGHTS)
"""
import os, re, sys, time, pathlib
import numpy as np, torch
from PIL import Image
from spandrel import ModelLoader

SITE = pathlib.Path(__file__).resolve().parent.parent / "site"
SRC, DST = SITE / "_blob_local", SITE / "_blob_hires"
DST.mkdir(exist_ok=True)
lib = (SITE / "assets" / "lib.js").read_text(encoding="utf-8", errors="replace")
fulls = [m.group(2) for m in re.finditer(r"kind:'model'[^\n]*?src:'/_blob/([0-9a-f]{32})'[^\n]*?full:'/_blob/([0-9a-f]{32})'", lib)]
print("full-size model pictures:", len(fulls), "| source dir exists:", SRC.exists(), flush=True)
wp = os.environ.get("VTON_SR_WEIGHTS", r"C:\dev\ais_local\sr\RealESRGAN_x4plus.pth")
model = ModelLoader().load_from_file(wp).to("cuda").eval().half()


def sr4(img, tile=256, pad=16):
    a = torch.from_numpy(np.asarray(img.convert("RGB")).astype(np.float32) / 255).permute(2, 0, 1)[None].half()
    _, _, H, W = a.shape
    out = torch.zeros(1, 3, H * 4, W * 4, dtype=torch.float16)
    for y in range(0, H, tile):
        for x in range(0, W, tile):
            y0, x0 = max(0, y - pad), max(0, x - pad)
            y1, x1 = min(H, y + tile + pad), min(W, x + tile + pad)
            with torch.no_grad():
                o = model(a[:, :, y0:y1, x0:x1].to("cuda")).cpu()
            oy, ox = (y - y0) * 4, (x - x0) * 4
            hh, ww = min(tile, H - y) * 4, min(tile, W - x) * 4
            out[:, :, y * 4:y * 4 + hh, x * 4:x * 4 + ww] = o[:, :, oy:oy + hh, ox:ox + ww]
    return Image.fromarray((out[0].float().clamp(0, 1).permute(1, 2, 0).numpy() * 255 + 0.5).astype(np.uint8))


t0, done = time.time(), 0
for i, h in enumerate(fulls):
    sp, dp = SRC / f"{h}.webp", DST / f"{h}.webp"
    if dp.exists():
        done += 1
        continue
    if not sp.exists():
        print("missing", h, flush=True)
        continue
    im = Image.open(sp).convert("RGB")
    w0, h0 = im.size
    if max(w0, h0) >= 2400:
        im.save(dp, "WEBP", quality=92)
    else:
        sr4(im).resize((w0 * 2, h0 * 2), Image.LANCZOS).save(dp, "WEBP", quality=92, method=4)
    done += 1
    print("%d/%d %s %dx%d -> %dx%d (%.0fs)" % (i + 1, len(fulls), h[:8], w0, h0, w0 * 2, h0 * 2, time.time() - t0), flush=True)
print("done", done, "of", len(fulls))
