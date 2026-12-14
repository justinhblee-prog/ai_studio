"""Style-catalog pictures that do not exist yet: the woman's nose shapes and the man's missing groups, drawn on the local engine (ComfyUI Qwen-Image-Edit-2511, 4-step).
Resumable: an existing output is skipped. Output: site/_blob_cat/<hash>.webp (the hash comes from catalog.js) and, for the woman's noses, site/img/cat/nose-XX.webp."""
import io, re, sys, time, pathlib, requests
from PIL import Image
B = "http://127.0.0.1:8188"; R = pathlib.Path(r"C:\dev\ai_studio_wt\local_vton"); SITE = R / "site"
RAW = pathlib.Path(r"C:\dev\ais_local\cmp\catgen"); RAW.mkdir(parents=True, exist_ok=True); BLOB = SITE / "_blob_cat"; BLOB.mkdir(exist_ok=True)
c = (SITE / "assets/catalog.js").read_text(encoding="utf-8", errors="replace")
def block(name):
    i = c.find(name + "={"); j = c.find("}", i); return dict(re.findall(r'"([a-z0-9]+-[a-z0-9]+)":\s*"_blob/([0-9a-f]{32})"', c[i:j + 1]))
MALE, FEM = block("C._male"), block("C._fem")
def arr(name):
    i = c.find("var " + name + "=[["); j = c.find("];", i); return c[i:j + 2]
COL = re.findall(r"\['(c\d\d)','[^']*','([^']+)','(#[0-9a-fA-F]{6})'", arr("COLORS"))
TEX = re.findall(r"\['(t\d\d)','[^']*','([^']+)'", arr("TEX"))
SKIN = re.findall(r"\['(\d\d)','[^']*','([^']+)'", arr("SKIN"))
TONE = re.findall(r"\['(s\d)','[^']*','(#[0-9a-fA-F]{6})'", arr("TONE"))
HAIRM = re.findall(r"\['(m\d\d)','[^']*','([^']+)'", c)
print("parsed:", len(COL), len(TEX), len(SKIN), len(TONE), len(HAIRM), flush=True)
TONEW = {"s1": "very light ivory", "s2": "ivory", "s3": "beige", "s4": "tan", "s5": "bronze", "s6": "dark brown", "s7": "deep dark brown", "s8": "very deep brown"}
SKIND = {"Smooth": "perfectly smooth and flawless", "Natural": "natural with visible natural skin texture", "Semi-matte": "semi-matte with a soft finish and no shine", "Dewy": "moist and dewy with a fresh glow",
         "Glow": "glowing with a bright healthy radiance", "Fine lines": "mature skin with a few fine lines", "Visible pores": "realistic skin with clearly visible pores", "Rosy": "rosy with a pink flush on the cheeks",
         "Freckled": "freckled across the nose and cheeks", "Blemished": "with a few blemishes and mild acne marks", "Dry": "dry-looking, slightly flaky", "Oily": "oily with a shiny T-zone",
         "Luminous": "luminous, satin-smooth with a soft sheen", "Rough": "rough, uneven texture", "Spotted": "with scattered dark spots and sun spots"}
MOOD = {"calm": "a calm neutral expression", "smile": "a warm bright smile showing teeth", "serious": "a serious intense expression", "confident": "a confident look with the chin slightly lifted and a faint smirk",
        "warm": "a warm gentle smile with soft eyes", "chic": "a cool chic look with the head slightly turned", "playful": "a playful look with a cheeky smile and one eye winking",
        "elegant": "an elegant refined expression with the head slightly tilted", "natural": "a natural relaxed candid expression"}
NOSE = {"01": "a straight nose with a gently lifted tip", "02": "a high, clearly defined nose bridge", "03": "a low, soft nose bridge", "04": "a narrow, sleek and refined nose", "05": "a small, cute nose",
        "06": "a long nose", "07": "a nose with a round tip", "08": "a wide nose with broader nostrils and a low, stable bridge", "09": "a sharp nose with a pointed tip and thin nostrils",
        "10": "a bulbous nose with a full rounded tip", "11": "an aquiline nose with a slight bump on the bridge", "12": "a perfectly straight arrow-like nose", "13": "an upturned nose with the tip tilted upward",
        "14": "a soft nose with a full gentle tip", "15": "a nose with a gently sloping, softly curved bridge"}
KEEP_M = "Keep his exact identity, face, eyes, the beige t-shirt, the plain light-grey studio backdrop and the soft studio light. Photorealistic portrait photo."
KEEP_F = "Keep her exact identity, skin tone, eyes, brows, lips, hair, the plain light-grey studio backdrop and the soft studio light. Photorealistic."
NOSE_F = "Tight close-up beauty photo of this same woman in three-quarter view, framed from the forehead to the lips so the nose is the focus, eyes and lips still visible. Change ONLY the shape of her nose to {s}; the difference must be clearly visible in the nose. " + KEEP_F
NOSE_M = "Tight close-up portrait of this same man in three-quarter view, framed from the forehead to the lips so the nose is the focus, eyes and lips still visible. Change ONLY the shape of his nose to {s}; the difference must be clearly visible in the nose. " + KEEP_M
JOBS = []   # (label, source, prompt, out_path, also_flat)
for k, s in NOSE.items():
    JOBS.append((f"F nose-{k}", "woman", NOSE_F.format(s=s), BLOB / f"{FEM['nose-' + k]}.webp", SITE / "img/cat" / f"nose-{k}.webp"))
for k, s in NOSE.items():
    JOBS.append((f"M nose-{k}", "man", NOSE_M.format(s=s), BLOB / f"{MALE['nose-' + k]}.webp", None))
for k, d in MOOD.items():
    JOBS.append((f"M mood-{k}", "man", f"Close-up head-and-shoulders portrait of this same man showing {d}. " + KEEP_M, BLOB / f"{MALE['mood-' + k]}.webp", None))
for k, n in HAIRM:
    if "hair-" + k in MALE: JOBS.append((f"M hair-{k}", "man", f"Change ONLY his hairstyle to a {n} men's hairstyle; show the whole hairstyle clearly. Keep his face, expression, beige t-shirt and the grey backdrop. Photorealistic portrait photo.", BLOB / f"{MALE['hair-' + k]}.webp", None))
for k, n in TEX:
    JOBS.append((f"M htex-{k}", "man", f"Change ONLY his hair texture to {n.lower()} hair, medium length, so that the texture is clearly visible. Keep his face, expression, beige t-shirt and the grey backdrop. Photorealistic portrait photo.", BLOB / f"{MALE['htex-' + k]}.webp", None))
for k, n, hx in COL:
    JOBS.append((f"M hcolor-{k}", "man", f"Dye ONLY his hair {n.lower()} (about {hx}); the hair colour must be clearly that colour. Keep his face, expression, beige t-shirt and the grey backdrop. Photorealistic portrait photo.", BLOB / f"{MALE['hcolor-' + k]}.webp", None))
for k, hx in TONE:
    JOBS.append((f"M tone-{k}", "man", f"Change ONLY his skin tone to {TONEW[k]} (about {hx}); keep the same features. " + KEEP_M, BLOB / f"{MALE['tone-' + k]}.webp", None))
for k, n in SKIN:
    JOBS.append((f"M skin-{k}", "man", f"Tight close-up portrait of this same man, his face filling the frame. Change ONLY his skin to look {SKIND[n]}. " + KEEP_M, BLOB / f"{MALE['skin-' + k]}.webp", None))
only = sys.argv[1].split(";") if len(sys.argv) > 1 and sys.argv[1] else None
print("jobs:", len(JOBS), flush=True)
def upload(im, name):
    b = io.BytesIO(); im.save(b, "PNG"); return requests.post(B + "/upload/image", files={"image": (name, b.getvalue(), "image/png")}, data={"overwrite": "true"}, timeout=60).json()["name"]
def graph(nm, prompt, seed):
    return {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "qwen_image_edit_2511_fp8mixed.safetensors", "weight_dtype": "default"}},
            "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
            "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}}, "4": {"class_type": "LoadImage", "inputs": {"image": nm}},
            "6": {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["4", 0], "upscale_method": "lanczos", "megapixels": 0.7, "resolution_steps": 16}},
            "10": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "prompt": prompt, "vae": ["3", 0], "image1": ["6", 0]}},
            "11": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "prompt": "", "vae": ["3", 0], "image1": ["6", 0]}},
            "12": {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["3", 0]}},
            "13": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", "strength_model": 1.0}},
            "14": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["13", 0], "shift": 3.0}},
            "15": {"class_type": "KSampler", "inputs": {"model": ["14", 0], "positive": ["10", 0], "negative": ["11", 0], "latent_image": ["12", 0], "seed": seed, "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
            "16": {"class_type": "VAEDecode", "inputs": {"samples": ["15", 0], "vae": ["3", 0]}}, "17": {"class_type": "SaveImage", "inputs": {"images": ["16", 0], "filename_prefix": "catgen"}}}
def run(nm, prompt, seed):
    r = requests.post(B + "/prompt", json={"prompt": graph(nm, prompt, seed)}, timeout=30); r.raise_for_status(); pid = r.json()["prompt_id"]; t0 = time.time()
    while time.time() - t0 < 600:
        h = requests.get(f"{B}/history/{pid}", timeout=30).json()
        if pid in h:
            if h[pid]["status"].get("status_str") == "error": raise RuntimeError("comfy error")
            im = h[pid]["outputs"]["17"]["images"][0]; return Image.open(io.BytesIO(requests.get(B + "/view", params=im, timeout=60).content)).convert("RGB")
        time.sleep(2)
    raise RuntimeError("timeout")
SRC = {"woman": Image.open(SITE / "img/cat/mood-elegant.webp").convert("RGB").resize((1024, 1024), Image.LANCZOS), "man": Image.open(r"C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio\sk6\jun_ref.png").convert("RGB")}
NM = {k: upload(v, f"catgen_{k}.png") for k, v in SRC.items()}
def to34(im):
    W, H = im.size; th = round(W * 4 / 3)
    if th <= H: y = (H - th) // 2; im = im.crop((0, y, W, y + th))
    else: tw = round(H * 3 / 4); x = (W - tw) // 2; im = im.crop((x, 0, x + tw, H))
    return im.resize((480, 640), Image.LANCZOS)
done = 0; t00 = time.time()
for label, who, prompt, out, flat in JOBS:
    if only and not any(label.startswith(o) for o in only): continue
    if out.exists() and out.stat().st_size > 0 and "--force" not in sys.argv: done += 1; continue
    t = time.time()
    try: im = run(NM[who], prompt, 11)
    except Exception as e: print("FAILED", label, e, flush=True); continue
    im.save(RAW / (label.replace(" ", "_") + ".png")); w = to34(im); w.save(out, "WEBP", quality=88)
    if flat: w.save(flat, "WEBP", quality=88)
    done += 1; print(f"{label} ok {time.time() - t:.0f}s ({done}/{len(JOBS)}, {(time.time() - t00) / 60:.0f} min)", flush=True)
print("ALL DONE", flush=True)
