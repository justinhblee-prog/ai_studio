import numpy as np, cv2, json, sys
from PIL import Image
from fashn_human_parser import FashnHumanParser
hp = FashnHumanParser(device='cpu')
for p in sys.argv[1:]:
    im = Image.open(p).convert('RGB'); w, h = im.size
    seg = np.asarray(hp.predict(im))
    if seg.shape != (h, w): seg = cv2.resize(seg.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    fg = (seg != 0).astype(np.uint8)
    ys, xs = np.where(fg)
    json.dump([int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())], open(p[:-4] + '_bbox.json', 'w'))
    er = cv2.erode(fg, np.ones((11, 11), np.uint8))
    er = cv2.GaussianBlur(er.astype(np.float32), (0, 0), 2)
    Image.fromarray((er * 255).astype(np.uint8)).save(p[:-4] + '_mask.png')
    print(p, xs.min(), xs.max(), ys.min(), ys.max(), flush=True)
