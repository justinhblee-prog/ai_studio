"""Find the generator's four-point sparkle in the restored catalogue pictures by matching the real mark (cut from the man's reference photo). Dry run unless --apply."""
import sys, pathlib, cv2, numpy as np
D = pathlib.Path(r"C:\dev\ai_studio_wt\local_vton\site\_blob_cat"); apply = "--apply" in sys.argv
ref = cv2.imread(r"C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio\sk6\jun_ref.png", cv2.IMREAD_GRAYSCALE).astype(np.float32)
hp = lambda a, s=6: a - cv2.GaussianBlur(a, (0, 0), s)
tpl0 = hp(ref)[1080 - 34:1080 + 34, 777 - 34:777 + 34]; tpl0 = tpl0 / (np.abs(tpl0).max() + 1e-6)
found = []; scores = []
for f in sorted(D.glob("*.webp")):
    im = cv2.imread(str(f)); H, W = im.shape[:2]; g = hp(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32))
    y0, x0 = int(H * .45), int(W * .45); reg = g[y0:, x0:]; best = (-1, None, 0)
    for s in (.4, .45, .5, .55, .6, .65, .7, .8, 1.0):
        t = cv2.resize(tpl0, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        if t.shape[0] >= reg.shape[0] or t.shape[1] >= reg.shape[1]: continue
        r = cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED); _, v, _, loc = cv2.minMaxLoc(r)
        if v > best[0]: best = (v, (loc[0] + x0 + t.shape[1] // 2, loc[1] + y0 + t.shape[0] // 2), t.shape[0])
    scores.append((best[0], f.name, best[1], best[2]))
    if best[0] > 0.5: found.append((f, best))
scores.sort(reverse=True)
print("images:", len(scores), "| sparkle found:", len(found)); print([round(s[0], 2) for s in scores[:60]])
print("score gap around the cut:", [round(s[0], 2) for s in scores if 0.3 < s[0] < 0.6][:20])
if apply:
    n = 0
    for f, b in found:
        im = cv2.imread(str(f)); m = np.zeros(im.shape[:2], np.uint8); cv2.circle(m, b[1], int(b[2] * 0.8), 255, -1)
        out = cv2.inpaint(im, m, 7, cv2.INPAINT_NS); cv2.imwrite(str(f), out, [cv2.IMWRITE_WEBP_QUALITY, 90]); n += 1
    print("painted", n)
else:
    tiles = []
    for f, b in found[:24]:
        im = cv2.imread(str(f)); cv2.circle(im, b[1], int(b[2] * 0.8), (0, 0, 255), 2); H, W = im.shape[:2]; tiles.append(cv2.resize(im[int(H * .45):, int(W * .45):], (200, 200)))
    if tiles:
        rows = [np.hstack(tiles[i:i + 6] + [np.zeros_like(tiles[0])] * (6 - len(tiles[i:i + 6]))) for i in range(0, len(tiles), 6)]; cv2.imwrite(r"C:\dev\ais_local\cmp\STARS_found.png", np.vstack(rows))

