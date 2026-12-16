import re, os, pathlib, collections
from PIL import Image
R = pathlib.Path(r"C:\dev\ai_studio_wt\local_vton")
c = (R / "site/assets/catalog.js").read_text(encoding="utf-8", errors="replace")
def block(name):
    i = c.find(name + "={"); j = c.find("}", i)
    return dict(re.findall(r'"([a-z0-9]+-[a-z0-9]+)":\s*"_blob/([0-9a-f]{32})"', c[i:j + 1]))
male, fem = block("C._male"), block("C._fem")
base = r"C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio"
def names(d):
    out = {}
    for dp, _, fs in os.walk(os.path.join(base, d)):
        for f in fs:
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")): out[os.path.splitext(f)[0]] = os.path.join(dp, f)
    return out
sk6, fo = names("sk6"), names("fem_out")
out = R / "site" / "_blob_cat"; out.mkdir(exist_ok=True)
done = collections.Counter(); miss = collections.defaultdict(list)
for label, mp, srcs in (("fem", fem, (fo, sk6)), ("male", male, (sk6, fo))):
    for key, h in mp.items():
        p = next((s[key] for s in srcs if key in s), None)
        if not p: miss[label + ":" + key.split("-")[0]].append(key); continue
        im = Image.open(p).convert("RGB"); s = 640 / max(im.size)
        if s < 1: im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
        im.save(out / f"{h}.webp", "WEBP", quality=86); done[label + ":" + key.split("-")[0]] += 1
print("restored per group:", dict(done)); print("no source file for:", {k: len(v) for k, v in miss.items()})
print("files:", len(list(out.glob('*.webp'))), "size MB:", round(sum(f.stat().st_size for f in out.glob('*.webp')) / 1e6, 1))
