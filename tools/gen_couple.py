"""Couple pictures for the style catalog (Character Studio gender 'couple'): the woman (expression/mood model) and the man (jun_ref) in one portrait, the option applied to both.
Resumable. Output: site/img/cat/couple/<cat>-<id>.webp and site/assets/catalog_couple.js (manifest + AISCAT.img hook)."""
import io, re, sys, json, time, pathlib, requests
from PIL import Image
B = "http://127.0.0.1:8188"; R = pathlib.Path(r"C:\dev\ai_studio_wt\local_vton"); SITE = R / "site"
OUT = SITE / "img/cat/couple"; OUT.mkdir(parents=True, exist_ok=True); RAW = pathlib.Path(r"C:\dev\ais_local\cmp\catgen_couple"); RAW.mkdir(parents=True, exist_ok=True)
c = (SITE / "assets/catalog.js").read_text(encoding="utf-8", errors="replace")
def arr(name):
    i = c.find("var " + name + "=[["); j = c.find("];", i); return c[i:j + 2]
FACE = re.findall(r"\['(\d\d)','[^']*','([^']+)'", arr("FACE")); SKIN = re.findall(r"\['(\d\d)','[^']*','([^']+)'", arr("SKIN"))
TEX = re.findall(r"\['(t\d\d)','[^']*','([^']+)'", arr("TEX")); COL = re.findall(r"\['(c\d\d)','[^']*','([^']+)','(#[0-9a-fA-F]{6})'", arr("COLORS")); TONE = re.findall(r"\['(s\d)','[^']*','(#[0-9a-fA-F]{6})'", arr("TONE"))
TONEW = {"s1": "very light ivory", "s2": "ivory", "s3": "beige", "s4": "tan", "s5": "bronze", "s6": "dark brown", "s7": "deep dark brown", "s8": "very deep brown"}
SKIND = {"Smooth": "perfectly smooth and flawless", "Natural": "natural with visible natural skin texture", "Semi-matte": "semi-matte with a soft finish and no shine", "Dewy": "moist and dewy with a fresh glow", "Glow": "glowing with a bright healthy radiance",
         "Fine lines": "mature skin with a few fine lines", "Visible pores": "realistic skin with clearly visible pores", "Rosy": "rosy with a pink flush on the cheeks", "Freckled": "freckled across the nose and cheeks", "Blemished": "with a few blemishes and mild acne marks",
         "Dry": "dry-looking, slightly flaky", "Oily": "oily with a shiny T-zone", "Luminous": "luminous, satin-smooth with a soft sheen", "Rough": "rough, uneven texture", "Spotted": "with scattered dark spots and sun spots"}
MOOD = {"calm": "a calm neutral expression", "smile": "a warm bright smile showing teeth", "serious": "a serious intense expression", "confident": "a confident look with the chin slightly lifted and a faint smirk", "warm": "a warm gentle smile with soft eyes",
        "chic": "a cool chic look with the heads slightly turned", "playful": "a playful look with cheeky smiles", "elegant": "an elegant refined expression with the heads slightly tilted", "natural": "a natural relaxed candid expression"}
AGES = {"20": "in their early twenties", "30": "in their thirties", "40": "in their forties", "50": "in their fifties with some grey hair", "60": "in their sixties with grey hair and some wrinkles"}
BASE = "A couple portrait of the same two people, the woman on the left and the man on the right, standing close with their shoulders touching, both facing the camera, framed from the chest up so that the pair fills a portrait frame. "
KEEP = " Keep both identities, the plain t-shirts, the plain light-grey studio backdrop and the soft studio light. Photorealistic portrait photo."
JOBS = []
for k, n in FACE: JOBS.append((f"face-{k}", BASE + f"Change ONLY both people's face shapes to {n.lower()} faces; the face shape must be clearly visible." + KEEP))
for k, d in MOOD.items(): JOBS.append((f"mood-{k}", BASE + f"Both show {d}." + KEEP))
for k, d in AGES.items(): JOBS.append((f"age-{k}", BASE + f"Both people are {d}." + KEEP))
for k, hx in TONE: JOBS.append((f"tone-{k}", BASE + f"Change ONLY both people's skin tone to {TONEW[k]} (about {hx})." + KEEP))
for k, n in SKIN: JOBS.append((f"skin-{k}", BASE + f"Change ONLY both people's skin to look {SKIND[n]}." + KEEP))
for k, n in TEX: JOBS.append((f"htex-{k}", BASE + f"Change ONLY both people's hair texture to {n.lower()} hair so that the texture is clearly visible." + KEEP))
for k, n, hx in COL: JOBS.append((f"hcolor-{k}", BASE + f"Dye ONLY both people's hair {n.lower()} (about {hx}); the hair colour must be clearly that colour." + KEEP))
print("couple jobs:", len(JOBS), flush=True)
def upload(im, name):
    b = io.BytesIO(); im.save(b, "PNG"); return requests.post(B + "/upload/image", files={"image": (name, b.getvalue(), "image/png")}, data={"overwrite": "true"}, timeout=60).json()["name"]
def graph(nm, prompt, seed):
    return {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "qwen_image_edit_2511_fp8mixed.safetensors", "weight_dtype": "default"}},
            "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
            "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}}, "4": {"class_type": "LoadImage", "inputs": {"image": nm}},
            "6": {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["4", 0], "upscale_method": "lanczos", "megapixels": 0.8, "resolution_steps": 16}},
            "10": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "prompt": prompt, "vae": ["3", 0], "image1": ["6", 0]}},
            "11": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "prompt": "", "vae": ["3", 0], "image1": ["6", 0]}},
            "12": {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["3", 0]}},
            "13": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", "strength_model": 1.0}},
            "14": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["13", 0], "shift": 3.0}},
            "15": {"class_type": "KSampler", "inputs": {"model": ["14", 0], "positive": ["10", 0], "negative": ["11", 0], "latent_image": ["12", 0], "seed": seed, "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
            "16": {"class_type": "VAEDecode", "inputs": {"samples": ["15", 0], "vae": ["3", 0]}}, "17": {"class_type": "SaveImage", "inputs": {"images": ["16", 0], "filename_prefix": "couplegen"}}}
def run(nm, prompt, seed):
    r = requests.post(B + "/prompt", json={"prompt": graph(nm, prompt, seed)}, timeout=30); r.raise_for_status(); pid = r.json()["prompt_id"]; t0 = time.time()
    while time.time() - t0 < 600:
        h = requests.get(f"{B}/history/{pid}", timeout=30).json()
        if pid in h:
            if h[pid]["status"].get("status_str") == "error": raise RuntimeError("comfy error")
            im = h[pid]["outputs"]["17"]["images"][0]; return Image.open(io.BytesIO(requests.get(B + "/view", params=im, timeout=60).content)).convert("RGB")
        time.sleep(2)
    raise RuntimeError("timeout")
def bg_of(im): return tuple(int(sum(im.getpixel(p)[i] for p in [(5, 5), (im.width - 6, 5)]) / 2) for i in range(3))
wom = Image.open(SITE / "img/cat/mood-calm.webp").convert("RGB"); man = Image.open(r"C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio\sk6\jun_ref.png").convert("RGB")
canvas = Image.new("RGB", (768, 1024), bg_of(wom))
wc = wom.crop((60, 0, 420, 480)).resize((400, 533), Image.LANCZOS); mc = man.resize((400, 536), Image.LANCZOS)
canvas.paste(wc, (0, 250)); canvas.paste(mc, (368, 250)); canvas.save(RAW / "_source.png"); NM = upload(canvas, "couple_src.png")
def to34(im):
    W, H = im.size; th = round(W * 4 / 3)
    if th <= H: y = (H - th) // 2; im = im.crop((0, y, W, y + th))
    else: tw = round(H * 3 / 4); x = (W - tw) // 2; im = im.crop((x, 0, x + tw, H))
    return im.resize((480, 640), Image.LANCZOS)
def manifest():
    keys = sorted(p.stem for p in OUT.glob("*.webp"))
    js = ("/* couple pictures of the style catalog (written by tools/gen_couple.py): Character Studio with gender 'couple' shows these when the key exists */\n(function(){var C=window.AISCAT;if(!C)return;C._couple=" + json.dumps({k: 1 for k in keys}) +
          ";var o=C.img;C.img=function(cat,id,sty,reg){var g=C.gender?C.gender():'f',k=cat+'-'+id;if(g==='c'&&C._couple[k])return 'img/cat/couple/'+k+'.webp';return o.apply(this,arguments)}})();\n")
    (SITE / "assets/catalog_couple.js").write_text(js, encoding="utf-8")
t00 = time.time(); n = 0
for key, prompt in JOBS:
    out = OUT / f"{key}.webp"
    if out.exists(): n += 1; continue
    t = time.time()
    try: im = run(NM, prompt, 11)
    except Exception as e: print("FAILED", key, e, flush=True); continue
    im.save(RAW / f"{key}.png"); to34(im).save(out, "WEBP", quality=88); manifest(); n += 1; print(f"{key} ok {time.time() - t:.0f}s ({n}/{len(JOBS)}, {(time.time() - t00) / 60:.0f} min)", flush=True)
manifest(); print("ALL DONE", flush=True)
