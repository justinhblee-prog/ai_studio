import sys, numpy as np, torch, trimesh
import nvdiffrast.torch as dr
from PIL import Image
p = sys.argv[1]
sc = trimesh.load(p, force='scene')
m = trimesh.util.concatenate(list(sc.geometry.values()))
v = m.visual
tex = np.asarray(v.material.baseColorTexture.convert('RGB')).astype(np.float32) / 255
dev = 'cuda'
V = torch.tensor(m.vertices, dtype=torch.float32, device=dev)
F = torch.tensor(m.faces, dtype=torch.int32, device=dev)
UV = torch.tensor(v.uv, dtype=torch.float32, device=dev)
UV = torch.stack([UV[:, 0], 1 - UV[:, 1]], 1)  # glb v flip
T = torch.tensor(tex, device=dev)[None]
N = torch.tensor(m.vertex_normals, dtype=torch.float32, device=dev)
ctx = dr.RasterizeCudaContext()
up = int(np.argmax(m.extents))
ax = [0, 1, 2]; ax.remove(up); a, b = ax
c0 = (V.min(0).values + V.max(0).values) / 2
V0 = V - c0
H, W = 1024, 700
imgs = []
for deg in (180, 135, 90, 0):  # front first then rotate
    t = np.deg2rad(deg); c, s = np.cos(t), np.sin(t)
    X = V0[:, a] * c + V0[:, b] * s
    Z = -V0[:, a] * s + V0[:, b] * c
    Y = V0[:, up]
    scale = 1.9 / (V0[:, up].max() - V0[:, up].min()).item()
    clip = torch.stack([X * scale * H / W, Y * scale, -Z * scale * 0.5, torch.ones_like(X)], 1)[None]
    rast, _ = dr.rasterize(ctx, clip, F, (H, W))
    uv, _ = dr.interpolate(UV[None], rast, F)
    col = dr.texture(T, uv, filter_mode='linear')
    msk = (rast[..., 3:] > 0).float()
    img = col * msk + (1 - msk) * 0.93
    imgs.append((img[0].clamp(0, 1).cpu().numpy() * 255).astype(np.uint8)[::-1])
Image.fromarray(np.concatenate(imgs, 1)).save(p[:-4] + '_nv.png')
print('ok', up)
