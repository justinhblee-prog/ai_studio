"""Re-project the face of the source photo onto the TRELLIS GLB texture.

Why: the generated face texture (eyes, lips) is too small for the 3D model's texture
resolution and comes out smudged.  The photo is a front view of a standing person, so an
orthographic projection of its head region onto the front-facing triangles gives a much
sharper, real face.  Works for photos with a plain background (the try-on engine output).
Anything unexpected -> the original GLB is returned unchanged (never raises).
"""
import io
import numpy as np


def reproject_face(glb_bytes: bytes, photo_bytes: bytes, head_frac: float = 0.17) -> bytes:
    try:
        return _run(glb_bytes, photo_bytes, head_frac)
    except Exception:
        return glb_bytes


def _run(glb_bytes, photo_bytes, head_frac):
    import trimesh
    from PIL import Image

    g = trimesh.load(io.BytesIO(glb_bytes), file_type="glb", force="mesh")
    mat = g.visual.material
    tex = np.array(mat.baseColorTexture.convert("RGBA"))
    H, W = tex.shape[:2]
    img = Image.open(io.BytesIO(photo_bytes)).convert("RGB")
    if max(img.size) > 2048:
        img.thumbnail((2048, 2048))
    photo = np.array(img).astype(np.float32)
    ph, pw = photo.shape[:2]

    corners = np.concatenate([photo[:8, :8].reshape(-1, 3), photo[:8, -8:].reshape(-1, 3)])
    if corners.std(0).max() > 12:          # not a plain background: skip
        return glb_bytes
    bg = np.median(corners, axis=0)
    mask = np.abs(photo - bg).sum(-1) > 40
    ys, xs = np.where(mask)
    if len(ys) < 1000:
        return glb_bytes
    top, bot, left, right = ys.min(), ys.max(), xs.min(), xs.max()
    Hp = float(bot - top)

    V = g.vertices
    ymin, ymax = V[:, 1].min(), V[:, 1].max()
    xc = (V[:, 0].min() + V[:, 0].max()) / 2
    scale = Hp / (ymax - ymin)
    # sanity: the photo figure and the mesh must have a similar aspect (same pose / framing)
    if abs((right - left) / Hp - (V[:, 0].max() - V[:, 0].min()) / (ymax - ymin)) > 0.12:
        return glb_bytes
    pxc = (left + right) / 2.0
    cx, cy, rx, ry = pxc, top + 0.085 * Hp, 0.041 * Hp, 0.058 * Hp

    fn = g.face_normals
    F = g.faces
    uv = g.visual.uv
    fc = V[F].mean(1)
    y_face = ymax - head_frac * (ymax - ymin)
    sel = np.where((fc[:, 1] > y_face - 0.02) & (fn[:, 2] > 0.15))[0]

    acc_w = np.zeros((H, W), np.float32)
    acc_c = np.zeros((H, W, 3), np.float32)
    for t in sel:
        tri = F[t]
        tu = uv[tri][:, 0] * (W - 1)
        tv = (1.0 - uv[tri][:, 1]) * (H - 1)
        x0, x1 = int(np.floor(tu.min())), int(np.ceil(tu.max()))
        y0, y1 = int(np.floor(tv.min())), int(np.ceil(tv.max()))
        if x1 - x0 > 200 or y1 - y0 > 200:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        gx = gx.ravel(); gy = gy.ravel()
        a = np.array([tu[0], tv[0]]); b = np.array([tu[1], tv[1]]); c = np.array([tu[2], tv[2]])
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-9:
            continue
        l1 = ((b[1] - c[1]) * (gx - c[0]) + (c[0] - b[0]) * (gy - c[1])) / d
        l2 = ((c[1] - a[1]) * (gx - c[0]) + (a[0] - c[0]) * (gy - c[1])) / d
        l3 = 1 - l1 - l2
        ok = (l1 >= -0.02) & (l2 >= -0.02) & (l3 >= -0.02) & (gx >= 0) & (gx < W) & (gy >= 0) & (gy < H)
        if not ok.any():
            continue
        l1, l2, l3, gx, gy = l1[ok], l2[ok], l3[ok], gx[ok], gy[ok]
        P = l1[:, None] * V[tri[0]] + l2[:, None] * V[tri[1]] + l3[:, None] * V[tri[2]]
        px = pxc + (P[:, 0] - xc) * scale
        py = top + (ymax - P[:, 1]) * scale
        x0f = np.clip(px, 0, pw - 1.001); y0f = np.clip(py, 0, ph - 1.001)
        xi = x0f.astype(int); yi = y0f.astype(int)
        fx = (x0f - xi)[:, None]; fy = (y0f - yi)[:, None]
        col = (photo[yi, xi] * (1 - fx) * (1 - fy) + photo[yi, xi + 1] * fx * (1 - fy)
               + photo[yi + 1, xi] * (1 - fx) * fy + photo[yi + 1, xi + 1] * fx * fy)
        m = mask[yi, xi]
        face_w = np.clip((fn[t, 2] - 0.15) / 0.5, 0, 1)
        vf = np.clip((P[:, 1] - (y_face - 0.02)) / 0.03, 0, 1)
        ex = (px - cx) / rx; ey = (py - cy) / ry
        ell = np.clip((1.0 - ex * ex - ey * ey) * 3.0, 0, 1)
        skin = ((col.mean(1) > 80) & (col[:, 0] >= col[:, 2])).astype(np.float32)
        w = (face_w * vf * m * ell * skin).astype(np.float32)
        acc_w[gy, gx] = np.maximum(acc_w[gy, gx], w)
        acc_c[gy, gx] = col

    if (acc_w > 0.5).sum() < 2000:
        return glb_bytes
    wm = acc_w[..., None]
    out = tex.copy()
    out[..., :3] = np.clip(tex[..., :3] * (1 - wm) + acc_c * wm, 0, 255).astype(np.uint8)
    mat.baseColorTexture = Image.fromarray(out)
    g.visual.material = mat
    res = g.export(file_type="glb")
    return res if isinstance(res, (bytes, bytearray)) else glb_bytes
