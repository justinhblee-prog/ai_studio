import numpy as np, cv2, sys, glob, os
from PIL import Image
from fashn_human_parser import FashnHumanParser, BODY_COVERAGE_TO_LABELS, CATEGORY_TO_BODY_COVERAGE, LABELS_TO_IDS
hp = FashnHumanParser(device='cpu')
P = r'C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio\images\library\model-01.png'
person = Image.open(P).convert('RGB')
w, h = person.size
D = r'C:\dev\ais_local\comfy'
# name -> category
cat = dict(oxford='tops', knit='tops', trench='tops', dress='one-pieces', trenchcoat='tops', floralwrap='one-pieces',
           pleatskirt='bottoms', leather='tops', stripesun='one-pieces', silkblouse='tops')
extra = {'tops': ['arms', 'hands'], 'one-pieces': ['arms', 'hands', 'legs'], 'bottoms': ['legs']}
pre = sys.argv[1:] or ['q2']
def ids_for(c):
    names = list(BODY_COVERAGE_TO_LABELS[CATEGORY_TO_BODY_COVERAGE[c]])
    for n in extra[c]:
        if n not in names: names.append(n)
    return [LABELS_TO_IDS[n] for n in names if n in LABELS_TO_IDS]
pa = np.asarray(person).astype(np.float32)
out = []
for p in pre:
    for f in sorted(glob.glob(rf'{D}\{p}_*.png')):
        k = os.path.basename(f)[len(p) + 1:-4]
        if k not in cat or k == 'sheet': continue
        c = cat[k]
        res = Image.open(f).convert('RGB').resize((w, h), Image.LANCZOS)
        ids = ids_for(c)
        def parse(img):
            seg = np.asarray(hp.predict(img))
            if seg.shape != (h, w):
                seg = cv2.resize(seg.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
            return np.isin(seg, ids)
        m0 = (parse(person) | parse(res)).astype(np.uint8)
        # colour harmonise Qwen output toward original using low-frequency diff measured away from the edit region
        ra = np.asarray(res).astype(np.float32)
        far = 1 - cv2.dilate(m0, np.ones((41, 41), np.uint8)).astype(np.float32)
        s = 40
        num = cv2.GaussianBlur((pa - ra) * far[..., None], (0, 0), s)
        den = cv2.GaussianBlur(far, (0, 0), s)[..., None] + 1e-4
        corr = num / den
        ra2 = np.clip(ra + corr * np.clip(den * 4, 0, 1), 0, 255)
        # tight mask: no dilation, small feather
        m = cv2.GaussianBlur(m0.astype(np.float32), (0, 0), 1.5)[..., None]
        o = ra2 * m + pa * (1 - m)
        im = Image.fromarray(np.clip(o + .5, 0, 255).astype(np.uint8))
        im.save(rf'{D}\r2_{p}_{k}.png')
        out.append(im.resize((w // 2, h // 2)))
        print('ok', p, k, flush=True)
sheet = Image.new('RGB', (sum(i.width for i in out) + 5 * len(out), out[0].height), 'white')
x = 0
for i in out:
    sheet.paste(i, (x, 0)); x += i.width + 5
sheet.save(rf'{D}\r2_{"_".join(pre)}_sheet.png')
print('done')
