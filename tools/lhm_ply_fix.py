"""Colour restore for LHM++ PLY output: the model emits compressed, slightly green-cast SH colours.
Per-channel opacity-weighted auto-levels (lo/hi percentiles) + optional gamma, written back as SH DC.
usage: ply_fix.py src dst [lo_pct=2] [hi_pct=98] [gamma=1.0] [opacity_delta=0]"""
import sys, numpy as np
src, dst = sys.argv[1], sys.argv[2]
lo_p = float(sys.argv[3]) if len(sys.argv) > 3 else 2.0
hi_p = float(sys.argv[4]) if len(sys.argv) > 4 else 98.0
gam = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0
dop = float(sys.argv[6]) if len(sys.argv) > 6 else 0.0
raw = open(src, 'rb').read()
i = raw.index(b'end_header\n') + len(b'end_header\n')
hdr = raw[:i].decode('latin1')
props = [x.split()[-1] for x in hdr.splitlines() if x.startswith('property')]
n = int([x for x in hdr.splitlines() if x.startswith('element vertex')][0].split()[-1])
dt = np.dtype([(k, '<f4') for k in props])
a = np.frombuffer(raw[i:i + n * dt.itemsize], dtype=dt).copy()
C0 = 0.28209479177387814
sig = 1 / (1 + np.exp(-a['opacity']))
rgb = np.stack([0.5 + C0 * a['f_dc_%d' % k] for k in range(3)], 1)
m = sig > 0.03
out = np.empty_like(rgb)
for c in range(3):
    v = rgb[m, c]
    lo, hi = np.percentile(v, lo_p), np.percentile(v, hi_p)
    out[:, c] = np.clip((rgb[:, c] - lo) / max(hi - lo, 1e-3), 0, 1)
out = out ** gam
# fog: very low-opacity splats carry a yellow-green cast; pull their chroma toward neutral grey
fog = sig < 0.05
if fog.any():
    g = out[fog].mean(1, keepdims=True)
    out[fog] = g + (out[fog] - g) * 0.3
for c in range(3):
    a['f_dc_%d' % c] = (out[:, c] - 0.5) / C0
if dop:
    a['opacity'] = np.clip(a['opacity'] + dop, -9, 9)
open(dst, 'wb').write(raw[:i] + a.tobytes())
print('ok', dst)
