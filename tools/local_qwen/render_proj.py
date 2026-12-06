import sys, numpy as np, torch, trimesh
import nvdiffrast.torch as dr
from PIL import Image
glb, photo = sys.argv[1], sys.argv[2]
sc = trimesh.load(glb, force='scene')
m = trimesh.util.concatenate(list(sc.geometry.values()))
v = m.visual
tex = np.asarray(v.material.baseColorTexture.convert('RGB')).astype(np.float32) / 255
ph = Image.open(photo).convert('RGB'); PW, PH = ph.size
pa = np.asarray(ph).astype(np.float32) / 255
bg = np.median(pa[5:40, 5:PW - 5].reshape(-1, 3), 0)
fg = (np.abs(pa - bg).sum(2) > 0.12)
ys, xs = np.where(fg)
import json; x0, x1, y0, y1 = json.load(open(photo[:-4] + '_bbox.json'))
print('fg bbox', x0, x1, y0, y1, flush=True)
dev = 'cuda'
Vn = m.vertices.copy()
cm = (Vn.min(0) + Vn.max(0)) / 2
hm = Vn[:, 1].max() - Vn[:, 1].min()
s = (y1 - y0) / hm
# image coords of each vertex (front orthographic, x right, y up)
ix = (x0 + x1) / 2 + (Vn[:, 0] - cm[0]) * s
iy = (y0 + y1) / 2 - (Vn[:, 1] - cm[1]) * s
P = np.stack([ix / PW, iy / PH], 1).astype(np.float32)
V = torch.tensor(Vn - cm, dtype=torch.float32, device=dev)
F = torch.tensor(m.faces, dtype=torch.int32, device=dev)
UV = torch.tensor(v.uv, dtype=torch.float32, device=dev); UV = torch.stack([UV[:, 0], 1 - UV[:, 1]], 1)
PU = torch.tensor(P, device=dev)
N = torch.tensor(m.vertex_normals, dtype=torch.float32, device=dev)
T = torch.tensor(tex, device=dev)[None]
PT = torch.tensor(pa, device=dev)[None]
MK = torch.tensor(np.asarray(Image.open(photo[:-4] + '_mask.png').convert('L')).astype(np.float32)[..., None] / 255, device=dev)[None]
MK = torch.tensor(np.asarray(Image.open(photo[:-4] + '_mask.png').convert('L')).astype(np.float32)[..., None] / 255, device=dev)[None]
ctx = dr.RasterizeCudaContext()
H, W = 1024, 700
outs = {0: [], 1: []}
for deg in (0, 25, 50, 80):
    t = np.deg2rad(deg); c, sn = np.cos(t), np.sin(t)
    X = V[:, 0] * c + V[:, 2] * sn; Z = -V[:, 0] * sn + V[:, 2] * c; Y = V[:, 1]
    k = 1.9 / hm
    clip = torch.stack([X * k * H / W, Y * k, -Z * k * 0.5, torch.ones_like(X)], 1)[None]
    rast, _ = dr.rasterize(ctx, clip, F, (H, W))
    uv, _ = dr.interpolate(UV[None], rast, F)
    base = dr.texture(T, uv, filter_mode='linear')
    pu, _ = dr.interpolate(PU[None], rast, F)
    ph_col = dr.texture(PT, pu.clamp(0, 1), filter_mode='linear')
    nn, _ = dr.interpolate(N[None], rast, F)
    nz = nn[..., 2:3] / (nn.norm(dim=-1, keepdim=True) + 1e-6)
    w = ((nz - 0.35) / 0.4).clamp(0, 1)
    w = w * dr.texture(MK, pu.clamp(0, 1), filter_mode='linear')
    w = w * dr.texture(MK, pu.clamp(0, 1), filter_mode='linear')
    msk = (rast[..., 3:] > 0).float()
    for j, col in ((0, base), (1, base * (1 - w) + ph_col * w)):
        img = col * msk + (1 - msk) * 0.93
        outs[j].append((img[0].clamp(0, 1).cpu().numpy() * 255).astype(np.uint8)[::-1])
rows = [np.concatenate(outs[j], 1) for j in (0, 1)]
Image.fromarray(np.concatenate(rows, 0)).save(glb[:-4] + '_proj.png')
print('ok')

