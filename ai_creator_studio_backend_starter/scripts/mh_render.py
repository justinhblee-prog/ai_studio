"""E-0b 3+5: ONE render job for the new engine floor - MakeHuman body + the minimal outfit (tee, jeans, sneakers wrapped around the posed body) lit and rendered with headless Blender (Cycles).

Runs under a Python 3.11 that has PyPI `bpy`, numpy, pydantic and Pillow (the server's own Python cannot import bpy); the server starts it with ``app/render3d_blender.py``:

    python scripts/mh_render.py < job.json        # job = {sex, measurements|null, garments:[top|bottom], pose, angles:[..], size:[w,h], samples, out_dir}

Writes ``<out_dir>/a<angle:03d>.png`` for every angle and prints one JSON line (timings, the solved body). Needs MH_DATA (MakeHuman's makehuman/data, CC0 assets).
Method = the design window's prototype (e0_blender_scene.py): the body is posed first (``app/mh_rig.py``), then each garment is cut from the body surface, smoothed and shrink-wrapped OUTSIDE the
POSED body, so it follows any pose. Angles are made by turning camera and lights, never the body.
shortcut: the default garments are a body-surface wrap (tight tee and jeans); ``top_mode: "pattern"`` sews a two-panel tee and drops it onto the standing body with Blender cloth (E-0b 3b, minimal: tee only,
standing pose only, pattern scaled from one prototype, fabric numbers are plausible presets not measured values): upgrade with per-garment patterns, measured fabrics and pose-by-pose draping.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

from app import mh_body, mh_rig, pose_rig  # noqa: E402

TO_M = 0.1                                  # MakeHuman decimetres -> metres


def _blender(p: np.ndarray) -> tuple[float, float, float]:
    """MakeHuman (x right, y up, z to viewer) -> Blender (x, -z, y) metres."""
    return float(p[0]) * TO_M, -float(p[2]) * TO_M, float(p[1]) * TO_M


SKIN_TONES = (0xF1D9C6, 0xE3B99A, 0xC68E6A, 0x8D5A3B)       # the studio's own four skin tones (site/assets/ais.js SK)


def _linear(rgb: int) -> tuple[float, float, float]:
    """0xRRGGBB (sRGB, as the studio stores colours) -> the linear values Blender's shaders take."""
    return tuple(((c / 255 + 0.055) / 1.055) ** 2.4 if c / 255 > 0.04045 else c / 255 / 12.92 for c in ((rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255))


def _material(name: str, colour, rough=0.5, sss=0.0, bump=0.0, scale=300.0, sheen=0.0, pattern=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*colour, 1)
    b.inputs["Roughness"].default_value = rough
    if sss:
        b.inputs["Subsurface Weight"].default_value = sss
        b.inputs["Subsurface Radius"].default_value = (1, 0.35, 0.2)
        b.inputs["Subsurface Scale"].default_value = 0.012
    if sheen:
        b.inputs["Sheen Weight"].default_value = sheen
    if bump:
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = scale, 8
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        nt.links.new(n.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    if pattern:
        _add_pattern(nt, b, colour, pattern[0], pattern[1])
    return m


PATTERNS = ("stripe", "check", "dot")


def _pattern_of(look: dict, part: str, base_default):
    """(kind, second colour in linear light) for ``top`` / ``bottom`` when the look asks for a pattern, else None. No second colour given = white on a dark garment, near-black on a light one."""
    kind = look.get(part + "_pattern")
    if kind not in PATTERNS:
        return None
    if look.get("pattern_colour") is not None:
        return kind, _linear(look["pattern_colour"])
    base = _linear(look[part]) if look.get(part) is not None else base_default
    return kind, ((0.9, 0.9, 0.9) if sum(base) / 3 < 0.35 else (0.06, 0.06, 0.08))


def _add_pattern(nt, bsdf, base, kind: str, colour2) -> None:
    """Stripes / checks / dots from Blender's own texture nodes in OBJECT space (metres), mixed over the base colour: the garments are built in body coordinates, so one stripe is about 2.5 cm on every body."""
    coord = nt.nodes.new("ShaderNodeTexCoord")
    if kind == "stripe":
        tex = nt.nodes.new("ShaderNodeTexWave")
        tex.wave_type, tex.bands_direction, tex.wave_profile = "BANDS", "X", "SAW"
        tex.inputs["Scale"].default_value, tex.inputs["Distortion"].default_value, tex.inputs["Detail"].default_value = 11, 0, 0
        nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
        out, op = tex.outputs["Fac"], "GREATER_THAN"
    elif kind == "check":
        tex = nt.nodes.new("ShaderNodeTexChecker")
        tex.inputs["Scale"].default_value = 32
        nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
        out, op = tex.outputs["Fac"], "GREATER_THAN"
    else:
        tex = nt.nodes.new("ShaderNodeTexVoronoi")
        tex.feature, tex.distance = "F1", "EUCLIDEAN"
        tex.inputs["Scale"].default_value = 34
        nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
        out, op = tex.outputs["Distance"], "LESS_THAN"
    cut = nt.nodes.new("ShaderNodeMath")
    cut.operation = op
    cut.inputs[1].default_value = 0.5 if kind != "dot" else 0.22
    nt.links.new(out, cut.inputs[0])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = (*base, 1)
    mix.inputs["B"].default_value = (*colour2, 1)
    nt.links.new(cut.outputs["Value"], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])


def _subsurf(ob, render_levels=2):
    s = ob.modifiers.new("subsurf", "SUBSURF")
    s.levels, s.render_levels = 1, render_levels


def _object(name: str, faces: list[list[int]], posed: np.ndarray, floor_z: float):
    """A Blender mesh of the given faces (indices into the full vertex array), vertices taken from the POSED body."""
    used = sorted({i for f in faces for i in f})
    remap = {old: new for new, old in enumerate(used)}
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(lambda q: (q[0], q[1], q[2] - floor_z))(_blender(posed[i])) for i in used], [], [[remap[i] for i in f] for f in faces])
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _wrap(ob, body, smooth_factor, iterations, offset, thickness):
    """Smooth the cut-out surface, push it OUTSIDE the posed body by ``offset`` metres, give it thickness."""
    m = ob.modifiers.new("smooth", "SMOOTH")
    m.factor, m.iterations = smooth_factor, iterations
    w = ob.modifiers.new("wrap", "SHRINKWRAP")
    w.target, w.wrap_mode, w.offset = body, "OUTSIDE_SURFACE", offset
    s = ob.modifiers.new("thick", "SOLIDIFY")
    s.thickness = thickness


def _strands(cap, body, tee, rgb, count: int, length: float = 0.62) -> int:
    """High-quality hair (design window prototype e1_hair_scene.py): strands rooted on the scalp cap, parted in the middle, falling past the shoulders and pushed out of the body and the tee.
    shortcut: a fixed long straight-wave style, no styles/length options, not simulated; upgrade when the studio's hair-style choice needs more than colour."""
    rnd, nprnd = __import__("random").Random(11), np.random.RandomState(11)
    dg = bpy.context.evaluated_depsgraph_get()

    def bvh(ob):
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        tree = BVHTree.FromPolygons([ob.matrix_world @ v.co for v in me.vertices], [list(q.vertices) for q in me.polygons])
        ev.to_mesh_clear()
        return tree

    bvh_b, bvh_t = bvh(body), (bvh(tee) if tee is not None else None)
    ev = cap.evaluated_get(dg)
    me = ev.to_mesh()
    cv = [cap.matrix_world @ v.co for v in me.vertices]
    polys = [q for q in (list(p.vertices) for p in me.polygons) if len(q) >= 3]
    ev.to_mesh_clear()
    top = max(v.z for v in cv)
    hc = Vector((sum(v.x for v in cv) / len(cv), sum(v.y for v in cv) / len(cv), top - 0.10))          # skull centre: a hand's width under the crown
    areas = np.array([(cv[q[1]] - cv[q[0]]).cross(cv[q[2]] - cv[q[0]]).length * 0.5 for q in polys])
    areas /= areas.sum()

    def push(pt, tree, off):
        loc, nrm, _, _ = tree.find_nearest(pt)
        return loc + nrm * off if loc is not None and (pt - loc).dot(nrm) < off else pt

    npts, strands = 34, []
    for _ in range(count):
        q = polys[nprnd.choice(len(polys), p=areas)]
        a, b = rnd.random(), rnd.random()
        if a + b > 1:
            a, b = 1 - a, 1 - b
        root = cv[q[0]] + (cv[q[1]] - cv[q[0]]) * a + (cv[q[2]] - cv[q[0]]) * b
        rel = root - hc
        out = Vector((rel.x, rel.y, 0))
        out = out.normalized() if out.length > 1e-5 else Vector((0, 1, 0))
        front, side = -out.y, (1.0 if rel.x >= 0 else -1.0)
        ln = length * rnd.uniform(0.8, 1.05)
        ph, amp, fr = 38 * (root.x + 0.6 * root.z) + rnd.uniform(-0.5, 0.5), rnd.uniform(0.009, 0.014), 10.5 + rnd.uniform(-0.6, 0.6)
        pts = []
        for j in range(npts):
            t = j / (npts - 1)
            pos = root + out * (0.018 + 0.075 * min(t * 3, 1)) + Vector((0, 0, -ln * t ** 0.95))
            if front > 0.02 and abs(rel.x) < 0.092:                      # grown over the face: part in the middle and fall beside it
                k = min(t * 4, 1)
                pos.x += (side * (0.092 + 0.012 * rnd.random()) - rel.x) * k
                pos.y += 0.014 * k
            wav = amp * math.sin(t * fr + ph) * min(t * 2, 1) * (0.4 + t)
            pos.x, pos.y = pos.x + wav, pos.y + wav * 0.35
            if t > 0.15:
                pos = push(pos, bvh_b, 0.006 + 0.004 * t)
                if bvh_t is not None:
                    pos = push(pos, bvh_t, 0.004)
            pts.append(pos)
        for _ in range(2):                                              # soften the kinks the pushing leaves
            for j in range(2, npts - 1):
                pts[j] = (pts[j - 1] + pts[j] * 2 + pts[j + 1]) * 0.25
        strands.append(pts)
    curves = bpy.data.hair_curves.new("hair")
    ob = bpy.data.objects.new("hair", curves)
    bpy.context.scene.collection.objects.link(ob)
    curves.add_curves([npts] * len(strands))
    curves.attributes["position"].data.foreach_set("vector", np.array([[p.x, p.y, p.z] for st in strands for p in st], dtype=np.float32).ravel())
    radius = curves.attributes["radius"] if "radius" in curves.attributes else curves.attributes.new("radius", "FLOAT", "POINT")
    radius.data.foreach_set("value", np.full(len(strands) * npts, 0.00022, dtype=np.float32))
    mat = bpy.data.materials.new("hair_strands")
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out_node, hb = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfHairPrincipled")
    if rgb is None:
        hb.parametrization = "MELANIN"
        hb.inputs["Melanin"].default_value, hb.inputs["Melanin Redness"].default_value = 0.9, 0.2
    else:
        hb.parametrization = "COLOR"
        hb.inputs["Color"].default_value = (*_linear(rgb), 1)
    hb.inputs["Roughness"].default_value, hb.inputs["Radial Roughness"].default_value, hb.inputs["Coat"].default_value = 0.28, 0.38, 0.15
    nt.links.new(hb.outputs[0], out_node.inputs[0])
    curves.materials.append(mat)
    return len(strands)


# --- E-0b 3b: pattern -> cloth (design window prototype e2_tee_pattern.py; numpy + Blender's own Delaunay, no scipy/matplotlib) ---
FABRICS = {          # cloth settings (mass kg, tension/compression, shear, bending) + look (roughness, bump, bump scale, sheen): plausible presets, NOT measured from real cloth
    "cotton": dict(mass=0.18, tension=18, shear=6, bending=0.6, rough=0.85, bump=0.25, scale=700, sheen=0.5),
    "denim": dict(mass=0.35, tension=40, shear=20, bending=8.0, rough=0.7, bump=0.4, scale=900, sheen=0.1),
    "knit": dict(mass=0.25, tension=8, shear=3, bending=0.3, rough=0.9, bump=0.6, scale=200, sheen=0.4),
    "linen": dict(mass=0.2, tension=30, shear=12, bending=3.0, rough=0.9, bump=0.5, scale=500, sheen=0.1),          # stiffer and rougher than cotton
    "silk": dict(mass=0.08, tension=12, shear=4, bending=0.15, rough=0.25, bump=0.0, scale=300, sheen=0.8),
}
PAT = dict(zn=0.715, nw=0.075, S=(0.19, 0.66), C1=(0.305, 0.60), C2=(0.295, 0.47), A=(0.225, 0.50), H=(0.265, 0.08))     # prototype metres, half a tee (x from the centre line, z up)
import os  # noqa: E402
XS_BASE = 0.835                             # panel width factor for the prototype's own chest (88.7 cm), scaled by this body's chest below; panel width factor: the prototype's panels are wider than this body's torso, which bunched the cloth (E-0b 3b candidate c won over: longer settling, neckline-only pin)
PATTERN_POSES = {"standing", "walking", "hand_on_hip"}
PAT_SP, PAT_YF, PAT_YB, SIM_FRAMES = 0.013, -0.19, 0.125, 130
TEE_CLOTH_QUALITY = 10
FLOOR_R = 60.0                      # the floor is huge so it reaches the horizon: the far floor falls dark with distance from the lamps and the wall below fades to the same dark
QUALITY = {                                    # answer 87 / appendix F: "preview" = a quicker, rougher cut (measured 2026-11-30: pattern tee 71 s -> 24 s, same drape, finer wrinkles missing)
    "final": dict(frames=130, grid=0.013, tee_quality=10, samples=None, hair_strands=True, trousers_pattern=True),
    "preview": dict(frames=70, grid=0.02, tee_quality=8, samples=8, hair_strands=False, trousers_pattern=True),   # trousers keep cloth quality 20 (it closes the thigh holes) and still take about a minute with the coarser grid and 70 frames: measured 63-67 s, penetration <= 4 cm, no holes
}


def _t(frame: int) -> int:
    """A keyframe timed for the 130-frame simulation, moved to this run's frame count."""
    return max(2, round(frame * SIM_FRAMES / 130))


def _dense(p, q):
    p, q = np.array(p), np.array(q)
    n = max(2, int(round(float(np.linalg.norm(q - p)) / 0.01)) + 1)
    return [tuple(p + (q - p) * i / (n - 1)) for i in range(n)]


def _inside(poly: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Even-odd point-in-polygon for many points at once."""
    x, y = pts[:, 0][:, None], pts[:, 1][:, None]
    x1, y1, x2, y2 = poly[:, 0][None], poly[:, 1][None], np.roll(poly[:, 0], -1)[None], np.roll(poly[:, 1], -1)[None]
    cross = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / np.where(y2 == y1, 1e-12, y2 - y1) + x1)
    return cross.sum(axis=1) % 2 == 1


def _triangulate(poly: np.ndarray, box):
    """A flat piece from its outline: a staggered grid of inner points inside ``box`` (x0, x1, z0, z1) + the outline points, Delaunay-triangulated, keeping the triangles inside. -> (points, triangles, outline index -> point index)."""
    x0, x1, z0, z1 = box
    gx, gz = np.meshgrid(np.arange(x0, x1, PAT_SP), np.arange(z0, z1, PAT_SP))
    grid = np.stack([gx.ravel() + np.where((gz.ravel() / PAT_SP).astype(int) % 2 == 0, 0, PAT_SP / 2), gz.ravel()], axis=1)
    keep = _inside(poly, grid) & (np.min(np.linalg.norm(grid[:, None] - poly[None], axis=2), axis=1) > 0.006)
    pts = [tuple(p) for p in poly] + [tuple(p) for p in grid[keep]]
    from mathutils import geometry
    vs, _e, fs, orig, _oe, _of = geometry.delaunay_2d_cdt([Vector(p) for p in pts], [], [], 0, 1e-7)
    where = {i: o for o, srcs in enumerate(orig) for i in srcs}
    cen = np.array([[sum(vs[i][0] for i in f) / len(f), sum(vs[i][1] for i in f) / len(f)] for f in fs])
    tris = [list(f) for f, ok in zip(fs, _inside(poly, cen)) if ok]
    return [(v[0], v[1]) for v in vs], tris, where


SHW = 0.15        # panels widen up to +15% towards the shoulder seam (0 left a 176 cm man's shoulder tops bare and the deepest hem penetration 6.9 cm; 0.15 covers them, 4.2 cm; 0.3 gave wings)
NZ = -0.03        # the neck corner of the pattern panels sits 3 cm BELOW the neck base: the rim above the shoulder seam fell as two floating white pads beside the neck (0.012 before); now a clean wide neckline


def _panel(scoop: float):
    """(flat panel as (x, z) points, triangles, seam point indices of this panel): outline of a whole tee front or back with a grid of inner points, triangulated."""
    segs = [_dense((0, PAT["H"][1]), PAT["H"]), _dense(PAT["H"], PAT["A"]), _dense(PAT["A"], PAT["C2"]), _dense(PAT["C2"], PAT["C1"]), _dense(PAT["C1"], PAT["S"]),
            _dense(PAT["S"], (PAT["nw"], PAT["zn"] + NZ)), _dense((PAT["nw"], PAT["zn"] + NZ), (0, PAT["zn"] - scoop))[:9]]
    half, last = [], {}
    for k, sg in enumerate(segs):
        half += sg if k == 0 else sg[1:]
        last[k] = len(half) - 1
    loop = half + [(-x, z) for (x, z) in half[::-1][1:-1]]
    n_half, poly = len(half), np.array(loop)
    out, tris, where = _triangulate(poly, (-0.31, 0.31, 0.05, 0.74))
    right = list(range(last[0], last[2] + 1)) + list(range(last[3], last[5] + 1))                    # side + underarm seam, shoulder seam
    seam = right + [n_half + (n_half - 2 - k) for k in right if 0 < k < n_half - 1]                      # ... and their mirror points on the left half
    return out, tris, [where[i] for i in seam]


def _pattern_tee(body, jeans, fabric: str, scale: float, neck_z: float, centre_y: float, look_top, chest_cm: float = 88.7, pattern=None):
    """Two flat panels sewn at shoulders, sides and underarms, dropped onto the body by cloth simulation (gravity ramps up so the seams close first). Returns the sewn tee object after SIM_FRAMES frames."""
    P = FABRICS[fabric]
    (pf, tf, sf), (pb, tb, sb) = _panel(0.075), _panel(0.02)
    nf = len(pf)
    xs = XS_BASE * min(1.4, max(0.85, chest_cm / 88.7))             # wider chests get wider panels (a broad male chest left the shoulders bare at the fixed width)
    taper = 0.5          # answer 88: flat panels 31 cm apart left the pinned shoulder corners standing out like wings seen from the side; closer at the shoulders (0.5) they drape; 0.8 widened the neckline too much
    shrink = lambda z: 1 - taper * min(1.0, max(0.0, (z - PAT["A"][1]) / (PAT["S"][1] - PAT["A"][1])))      # the two panels start closer to each other towards the shoulders
    verts = [(x * xs * (1 + 2 * SHW * (1 - shrink(z))), centre_y + (PAT_YF + 0.03) * scale * shrink(z), neck_z + (z - PAT["zn"]) * scale) for x, z in pf] + [(x * xs * (1 + 2 * SHW * (1 - shrink(z))), centre_y + (PAT_YB + 0.03) * scale * shrink(z), neck_z + (z - PAT["zn"]) * scale) for x, z in pb]
    faces = tf + [[i + nf for i in t] for t in tb]
    # the two panels have the same outline points but may be triangulated in different vertex order: a seam joins front point k with the back point at the same place
    index_b = {(round(x, 5), round(z, 5)): i for i, (x, z) in enumerate(pb)}
    edges = [(i, index_b[(round(pf[i][0], 5), round(pf[i][1], 5))] + nf) for i in sf if (round(pf[i][0], 5), round(pf[i][1], 5)) in index_b]
    me = bpy.data.meshes.new("tee")
    me.from_pydata(verts, edges, faces)
    me.update()
    for poly in me.polygons:
        poly.use_smooth = True
    tee = bpy.data.objects.new("tee", me)
    bpy.context.scene.collection.objects.link(tee)
    cl = tee.modifiers.new("cloth", "CLOTH")
    cs = cl.settings
    cs.quality, cs.mass = TEE_CLOTH_QUALITY, P["mass"]
    cs.tension_stiffness = cs.compression_stiffness = P["tension"]
    cs.shear_stiffness, cs.bending_stiffness = P["shear"], P["bending"]
    cs.tension_damping = cs.compression_damping = cs.shear_damping = 6
    cs.bending_damping, cs.air_damping = 0.5, 1.2
    cs.use_sewing_springs, cs.sewing_force_max = True, 6
    cl.collision_settings.distance_min, cl.collision_settings.use_self_collision, cl.collision_settings.self_distance_min = 0.004, True, 0.003
    cl.point_cache.frame_end = SIM_FRAMES
    pin = tee.vertex_groups.new(name="shoulder_pin")             # (shoulder seams only, 0.64-0.70 m of the prototype: the neck rim above stays free, pinned it stood up as a thin needle at the back of the neck, measured on a 182 cm man)
    # the neckline and shoulder seams are held in place while the cloth settles, then let go (without it the tee slides off the shoulders)
    pin.add([i for i, v in enumerate(verts) if neck_z + (0.64 - PAT["zn"]) * scale < v[2] <= neck_z + (0.70 - PAT["zn"]) * scale], 1.0, "REPLACE")
    cs.vertex_group_mass = "shoulder_pin"
    cs.pin_stiffness = 1.0
    cs.keyframe_insert("pin_stiffness", frame=_t(95))
    cs.pin_stiffness = 0.0
    cs.keyframe_insert("pin_stiffness", frame=_t(110))
    body.modifiers.new("col", "COLLISION")
    body.collision.thickness_outer, body.collision.cloth_friction = 0.004, 20
    if jeans is not None:
        jeans.modifiers.new("col", "COLLISION")
    ew = cs.effector_weights
    ew.gravity = 0.0
    ew.keyframe_insert("gravity", frame=1)
    ew.keyframe_insert("gravity", frame=_t(45))
    ew.gravity = 1.0
    ew.keyframe_insert("gravity", frame=_t(90))
    tee.data.materials.append(_material("cotton", _linear(look_top) if look_top is not None else (0.80, 0.79, 0.77), P["rough"], 0, P["bump"], P["scale"], P["sheen"], pattern))
    thick = tee.modifiers.new("thick", "SOLIDIFY")
    thick.thickness = 0.0025
    _subsurf(tee)
    return tee


def _pattern_jeans(body, lm: dict, look_bottom, pattern=None):
    """Two flat leg-and-waist panels (front, back) sewn at both outer seams, both inseams and the crotch, dropped onto the standing legs by cloth simulation; the waist is held until the cloth has settled.
    ``lm`` = landmarks in metres taken from this body: waist_z, hip_z, crotch_z, hem_z, hip_cx/ankle_cx (leg centre x), y (hip joint depth), waist_hw/hip_hw (half widths of one panel)."""
    P = FABRICS["denim"]
    li, lo = max(0.012, lm["ankle_cx"] - 0.075), lm["ankle_cx"] + 0.075
    corners = [(-lm["waist_hw"], lm["waist_z"]), (lm["waist_hw"], lm["waist_z"]), (lm["hip_hw"], lm["hip_z"]), (lo, lm["hem_z"]), (li, lm["hem_z"]), (0.0, lm["crotch_z"]), (-li, lm["hem_z"]), (-lo, lm["hem_z"]), (-lm["hip_hw"], lm["hip_z"])]
    loop, sewn, at = [], set(), 0
    for k in range(len(corners)):
        seg = _dense(corners[k], corners[(k + 1) % len(corners)])
        seg = seg if k == 0 else seg[1:]
        if k == len(corners) - 1:
            seg = seg[:-1]                                                   # the last segment ends on the first corner
        loop += seg
        if k in (1, 2, 4, 5, 7, 8):                                          # outer seams (hip down to hem, both sides), inseams + crotch
            sewn |= set(range(at, at + len(seg)))
        at += len(seg)
    poly = np.array(loop)
    pts, tris, where = _triangulate(poly, (-lm["hip_hw"] - 0.01, lm["hip_hw"] + 0.01, lm["hem_z"] - 0.01, lm["waist_z"] + 0.01))
    nf = len(pts)
    yf, yb = lm["y"] - 0.11, lm["y"] + 0.11                      # 0.11/25 was the best of 5 tries (0.15 left the seams open, 0.10 and 0.13 tore thigh holes): still one small hole at the thigh
    verts = [(x, yf, z) for x, z in pts] + [(x, yb, z) for x, z in pts]
    faces = tris + [[i + nf for i in t] for t in tris]
    edges = [(where[i], where[i] + nf) for i in sorted(sewn)]
    me = bpy.data.meshes.new("jeans")
    me.from_pydata(verts, edges, faces)
    me.update()
    for poly_ in me.polygons:
        poly_.use_smooth = True
    ob = bpy.data.objects.new("jeans", me)
    bpy.context.scene.collection.objects.link(ob)
    cl = ob.modifiers.new("cloth", "CLOTH")
    cs = cl.settings
    cs.quality, cs.mass = 20, P["mass"]                          # quality 10 let the cloth tunnel through the thigh (holes); 20 + a 0.008 collision distance closed them all (about 200 s for tee + trousers)
    cs.tension_stiffness = cs.compression_stiffness = P["tension"]
    cs.shear_stiffness, cs.bending_stiffness = P["shear"], P["bending"]
    cs.tension_damping = cs.compression_damping = cs.shear_damping = 6
    cs.bending_damping, cs.air_damping = 0.5, 1.2
    cs.use_sewing_springs, cs.sewing_force_max = True, 25
    cl.collision_settings.distance_min, cl.collision_settings.use_self_collision, cl.collision_settings.self_distance_min = 0.008, True, 0.003
    cl.point_cache.frame_end = SIM_FRAMES
    pin = ob.vertex_groups.new(name="waist_pin")
    pin.add([i for i, v in enumerate(verts) if v[2] > lm["waist_z"] - 0.03], 1.0, "REPLACE")
    cs.vertex_group_mass = "waist_pin"
    cs.pin_stiffness = 1.0
    cs.keyframe_insert("pin_stiffness", frame=_t(95))
    cs.pin_stiffness = 0.0
    cs.keyframe_insert("pin_stiffness", frame=_t(110))
    if not any(m.type == "COLLISION" for m in body.modifiers):
        body.modifiers.new("col", "COLLISION")
        body.collision.thickness_outer, body.collision.cloth_friction = 0.004, 20
    ew = cs.effector_weights
    ew.gravity = 0.0
    ew.keyframe_insert("gravity", frame=1)
    ew.keyframe_insert("gravity", frame=_t(45))
    ew.gravity = 1.0
    ew.keyframe_insert("gravity", frame=_t(90))
    ob.data.materials.append(_material("denim", _linear(look_bottom) if look_bottom is not None else (0.012, 0.013, 0.018), 0.7, 0, 0.0, pattern=pattern))
    thick = ob.modifiers.new("thick", "SOLIDIFY")
    thick.thickness = 0.003
    _subsurf(ob)
    return ob


def _simulate():
    sc = bpy.context.scene
    for f in range(1, SIM_FRAMES + 1):
        sc.frame_set(f)


def build_body(data: mh_body.BodyData, sex: str, measurements: dict | None):
    """(rest vertices, info) - the preset's four numbers overridden by whatever the caller typed; the solver clamps what the macro targets cannot reach."""
    target = dict(mh_body.PRESET_CM[sex])
    target.update({k: float(v) for k, v in (measurements or {}).items() if k in target})
    solved = mh_body.solve(data, sex, target)
    rest, _ = mh_body.build(data, sex, **solved["sliders"])
    return rest, {"wanted": target, "measured": solved["measured"], "max_abs_error_cm": solved["max_abs_error_cm"], "clamped": solved["clamped"]}


def main() -> int:
    global PAT_SP, SIM_FRAMES, TEE_CLOTH_QUALITY
    job = json.load(sys.stdin)
    t_start = time.time()
    preset = QUALITY[job.get("quality") or "final"]
    SIM_FRAMES, PAT_SP, TEE_CLOTH_QUALITY = preset["frames"], preset["grid"], preset["tee_quality"]
    data = mh_body.BodyData.load()
    look = job.get("look") or {}
    sex, kinds, angles = job["sex"], set(job.get("garments") or []), [int(a) for a in job["angles"]]
    out = Path(job["out_dir"])
    if not out.is_absolute():
        raise SystemExit("out_dir must be an absolute path")
    out.mkdir(parents=True, exist_ok=True)
    rest, info = build_body(data, sex, job.get("measurements"))
    rig = mh_rig.Rig.load(data, rest)
    posed = rig.skin(rest, pose_rig.POSE_DEGREES[job.get("pose") or "standing"])
    body_ids = np.unique(data.tris)
    floor_z = float(posed[body_ids][:, 1].min()) * TO_M
    height = float(posed[body_ids][:, 1].max() * TO_M - floor_z)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    body = _object("body", data.quads["body"], posed, floor_z)
    _subsurf(body)
    body.data.materials.append(_material("skin", _linear(SKIN_TONES[look["skin"]]) if look.get("skin") is not None else (0.50, 0.29, 0.20), 0.45, 0.3, 0.06, 420))
    for g in ("helper-l-eye", "helper-r-eye"):
        eye = _object(g, data.quads[g], posed, floor_z)
        _subsurf(eye, 1)
        eye.data.materials.append(_material("eye", (0.05, 0.035, 0.03), 0.08))
    eye_faces = [i for f in data.quads["helper-l-eye"] for i in f]
    eye_top, eye_z = float(rest[eye_faces][:, 1].max()), float(rest[eye_faces][:, 2].mean())
    # face features: the body mesh has no brow or lip faces, so a strip of body faces above each eye (brows) and around the mouth joint (lips) is cut out as a thin skin-hugging layer with its own colour
    eye_ctr = {g: rest[[i for f in data.quads[g] for i in f]].mean(axis=0) for g in ("helper-l-eye", "helper-r-eye")}
    mouth = rest[[i for f in data.quads["joint-mouth"] for i in f]].mean(axis=0)
    BR = {"BW": 0.40, "BLO": 0.10, "BHI": 0.21, "LW": 0.30, "LH": 0.08, "LOFF": -0.22 if sex == "female" else -0.31}          # measured by trial on the default body: the brows sit just above the eyes, the lips just under the nose
    brow_faces = [f for f in data.quads["body"] if any(abs(rest[f][:, 0].mean() - c[0]) < BR["BW"] and c[1] + BR["BLO"] < rest[f][:, 1].mean() < c[1] + BR["BHI"] and rest[f][:, 2].mean() > c[2] - 0.15 for c in eye_ctr.values())]
    lip_faces = [f for f in data.quads["body"] if abs(rest[f][:, 0].mean() - mouth[0]) < BR["LW"] and abs(rest[f][:, 1].mean() - (mouth[1] + BR["LOFF"])) < BR["LH"] and rest[f][:, 2].mean() > mouth[2] - 0.3]
    for name, faces, colour in (("brows", brow_faces, (0.02, 0.014, 0.012)), ("lips", lip_faces, (0.42, 0.13, 0.13))):
        if faces:
            ob = _object(name, faces, posed, floor_z)
            _wrap(ob, body, 0.5, 2, 0.0008, 0.0004)
            ob.data.materials.append(_material(name, colour, 0.35))
    # the cap: the hairline comes lower on the forehead/sides and the back reaches the nape (bob for women -0.9, shorter for men -0.5); before (0.25 / -0.2) the sides and back looked shaved
    hair_faces = [f for f in data.quads["helper-hair"] if rest[f][:, 1].mean() > eye_top + 0.05 or (rest[f][:, 2].mean() < eye_z - 0.6 and rest[f][:, 1].mean() > eye_top + (-0.9 if job["sex"] == "female" else -0.5))]
    hair = _object("hair", hair_faces, posed, floor_z)
    _subsurf(hair)
    hair.data.materials.append(_material("hair", _linear(look["hair"]) if look.get("hair") is not None and look["hair"] >= 0 else (0.035, 0.022, 0.016), 0.32, sheen=0.6))

    # Garments are cut by BODY PART (from the skin weights: 0 torso/head, 1-2 arms, 3-4 legs) and by heights measured from this body's own joints, so a broad or short body gets the same cut.
    labels = mh_rig.part_labels(rig, len(rest))

    def joint_y(name: str) -> float:
        return float(rig.heads[rig.index[name]][1])

    collar, hem = joint_y("neck01") - 0.10, joint_y("upperleg01.L") - 0.26           # the tee: from just below the neck base (a crew neck; 0.37 left a wide off-the-shoulder neckline) down to just below the hip joint
    waist, ankle = joint_y("spine04") - 0.14, joint_y("foot.L")                       # jeans: waist down to just above the ankle; shoes: below the ankle joint

    def faces_where(pred):
        return [f for f in data.quads["body"] if pred(rest[f], int(np.bincount(labels[f]).argmax()))]

    shoulders = [rig.heads[rig.index[b]] for b in ("upperarm01.L", "upperarm01.R")]
    cut: dict[str, int] = {}                                                            # faces cut per garment: a regression check on the cutting rules (scripts/blender_selftest.py)
    jeans_pattern_ok = "bottom" in kinds and job.get("bottom_mode") == "pattern" and preset["trousers_pattern"] and (job.get("pose") or "standing") == "standing"      # trousers: standing only (the flat legs cannot follow a stride or a seat)
    pattern_wanted = "top" in kinds and job.get("top_mode") == "pattern"
    pattern_ok = pattern_wanted and (job.get("pose") or "standing") in PATTERN_POSES           # the poses it was checked on (picture, 2026-11-30): arms_raised leaves the sleeves rolled on the shoulders and sitting tears through the body, so those use the wrap
    fabric = job.get("fabric") or "cotton"
    top_colour = look["top"] if look.get("top") is not None else None
    top_pat, bottom_pat = _pattern_of(look, "top", (0.80, 0.79, 0.77)), _pattern_of(look, "bottom", (0.012, 0.013, 0.018))
    if "top" in kinds and not pattern_ok:
        def tee(v, part):
            h = v[:, 1].mean()
            if part == 0:
                return hem < h < collar
            if part in (3, 4):                                                    # the hip sides are weighted to the legs: above the trousers' top they still belong to the tee (a skin band showed there)
                return waist - 0.6 < h < collar
            return part in (1, 2) and h < collar and min(float(np.linalg.norm(v.mean(axis=0) - s)) for s in shoulders) < 1.7      # sleeves: arm faces within 17 cm of a shoulder joint
        tee_faces = faces_where(tee)
        cut["tee"] = len(tee_faces)
        top = _object("tee", tee_faces, posed, floor_z)
        _wrap(top, body, 1.0, 14, 0.011, 0.0025)
        _subsurf(top)
        P = FABRICS[fabric]
        top.data.materials.append(_material("cotton", _linear(top_colour) if top_colour is not None else (0.80, 0.79, 0.77), P["rough"], 0, P["bump"], P["scale"], P["sheen"], top_pat))
    if "bottom" in kinds:
        jeans_faces = faces_where(lambda v, part: part in (0, 3, 4) and ankle + 0.25 < v[:, 1].mean() < waist)
        shoe_faces = faces_where(lambda v, part: part in (3, 4) and v[:, 1].mean() < ankle)
        cut["jeans"], cut["shoes"] = len(jeans_faces), len(shoe_faces)
        if not jeans_pattern_ok:
            jeans = _object("jeans", jeans_faces, posed, floor_z)
            _wrap(jeans, body, 0.8, 4, 0.007, 0.003)
            _subsurf(jeans)
            jeans.data.materials.append(_material("denim", _linear(look["bottom"]) if look.get("bottom") is not None else (0.012, 0.013, 0.018), 0.7, 0, 0.0, pattern=bottom_pat))
        shoes = _object("shoes", shoe_faces, posed, floor_z)
        _wrap(shoes, body, 1.0, 6, 0.009, 0.004)
        _subsurf(shoes)
        shoes.data.materials.append(_material("leather", (0.82, 0.82, 0.80), 0.35, 0, 0.05, 300))

    if pattern_ok or jeans_pattern_ok:
        tee_ob = jeans_ob = None
        if jeans_pattern_ok:
            hip = _blender(rig.heads[rig.index["upperleg01.L"]])
            hip_z = joint_y("upperleg01.L") * TO_M - floor_z
            # trousers ease: men get up to 3 cm more as the hip measure goes 95 -> 101 cm (thicker thighs); a hip-waist gap above 25 cm makes +5 cm flare the waist corners (measured: 175 cm woman hips 104/waist 77 flares from +5, clean at +3.5), so the ease drops by up to 1.5 cm as the gap goes 25 -> 27.5 cm
            lm = dict(waist_z=waist * TO_M - floor_z, hip_z=hip_z, crotch_z=hip_z - 0.07, hem_z=(ankle + 0.25) * TO_M - floor_z, ankle_cx=abs(_blender(rig.heads[rig.index["foot.L"]])[0]), y=hip[1],
                      hip_hw=info["measured"]["hips_cm"] / 400 + (0.05 - 0.015 * min(1.0, max(0.0, (info["measured"]["hips_cm"] - info["measured"]["waist_cm"] - 25) / 2.5))) + (0.03 * min(1.0, max(0.0, (info["measured"]["hips_cm"] - 95) / 6)) if sex == "male" else 0.0), waist_hw=info["measured"]["waist_cm"] / 400 + 0.015)
            jeans_ob = _pattern_jeans(body, lm, look["bottom"] if look.get("bottom") is not None else None, bottom_pat)
        if pattern_ok:
            spine = [_blender(rig.heads[rig.index["spine03"]])]
            tee_ob = _pattern_tee(body, None if jeans_pattern_ok else bpy.data.objects.get("jeans"), fabric, height / 1.65, _blender(rig.heads[rig.index["neck01"]])[2] - floor_z, spine[0][1], top_colour, info["measured"]["chest_cm"], top_pat)
        _simulate()
        dg = bpy.context.evaluated_depsgraph_get()
        for key, ob in (("tee", tee_ob), ("jeans", jeans_ob)):
            if ob is not None:
                cut[key] = len(ob.data.polygons)
                zs = [v.co[2] for v in ob.evaluated_get(dg).to_mesh().vertices]
                cut[key + "_hem_frac"], cut[key + "_top_frac"] = round(min(zs) / height, 3), round(max(zs) / height, 3)
    # G-4/G-6 gate (engine plan): how far the garments sink INTO the body. A garment vertex is inside when it lies behind the body surface (negative side of the nearest face normal).
    # <name>_pen_frac = share of vertices inside by more than 1 mm, <name>_pen_max_cm = the deepest one.
    from mathutils.bvhtree import BVHTree
    _dg = bpy.context.evaluated_depsgraph_get()
    _bvh = BVHTree.FromObject(body, _dg)
    for _name in ("tee", "jeans"):
        _ob = bpy.data.objects.get(_name)
        if _ob is None:
            continue
        _verts = [_ob.matrix_world @ v.co for v in _ob.evaluated_get(_dg).to_mesh().vertices]
        _depths = []
        for _p in _verts:
            _loc, _nrm, _i, _d = _bvh.find_nearest(_p)
            _depths.append(_d if _loc is not None and (_p - _loc).dot(_nrm) < 0 else 0.0)
        cut[_name + "_pen_frac"] = round(sum(1 for d in _depths if d > 0.001) / max(1, len(_depths)), 4)
        cut[_name + "_pen_max_cm"] = round(max(_depths, default=0.0) * 100, 2)
    if job.get("hair_style") == "strands" and preset["hair_strands"]:
        hair.data.materials.clear()
        hair.data.materials.append(_material("scalp", (0.02, 0.012, 0.009), 0.6))                       # a dark base so no skin shows between the strands
        cut["hair_strands"] = _strands(hair, body, bpy.data.objects.get("tee"), look["hair"] if look.get("hair") is not None and look["hair"] >= 0 else None, int(job.get("hair_strands", 6000)))

    floor = bpy.data.objects.new("floor", bpy.data.meshes.new("floor"))
    floor.data.from_pydata([(-FLOOR_R, -FLOOR_R, 0), (FLOOR_R, -FLOOR_R, 0), (FLOOR_R, FLOOR_R, 0), (-FLOOR_R, FLOOR_R, 0)], [], [(0, 1, 2, 3)])
    floor.data.materials.append(_material("floor", (0.48, 0.47, 0.50), 0.9))
    sc.collection.objects.link(floor)
    world = bpy.data.worlds.new("w")
    sc.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.78, 0.77, 0.8, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.3
    # the wall fades to the floor's own brightness at the horizon, so there is no visible edge where the floor ends (a flat grey wall met the bright floor in a hard line)
    wn = world.node_tree.nodes
    wtc, wsep, wmap = wn.new("ShaderNodeTexCoord"), wn.new("ShaderNodeSeparateXYZ"), wn.new("ShaderNodeMapRange")
    wmap.inputs["From Min"].default_value, wmap.inputs["From Max"].default_value = 0.0, 0.6
    wmap.inputs["To Min"].default_value, wmap.inputs["To Max"].default_value = 0.17, 0.5
    world.node_tree.links.new(wtc.outputs["Generated"], wsep.inputs["Vector"])
    world.node_tree.links.new(wsep.outputs["Z"], wmap.inputs["Value"])
    world.node_tree.links.new(wmap.outputs["Result"], world.node_tree.nodes["Background"].inputs["Strength"])
    pivot = bpy.data.objects.new("pivot", None)
    sc.collection.objects.link(pivot)
    centre_z = height * 0.55
    for name, loc, energy, size, colour in (("key", (-2.2, -2.6, 2.6), 260, 1.6, (1, 0.95, 0.88)), ("fill", (2.6, -2.2, 1.3), 60, 2.5, (0.92, 0.95, 1)), ("rim", (1.2, 2.6, 2.3), 220, 1.0, (1, 1, 1))):
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.energy, lamp.size, lamp.color = energy, size, colour
        ob = bpy.data.objects.new(name, lamp)
        sc.collection.objects.link(ob)
        ob.location, ob.parent = loc, pivot
        ob.rotation_euler = (Vector((0, 0, 1.0)) - ob.location).to_track_quat("-Z", "Y").to_euler()
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 70
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.location, cam.parent = (0, -5.0, centre_z), pivot
    cam.rotation_euler = (math.radians(88.5), 0, 0)
    sc.render.engine, sc.cycles.device = "CYCLES", "CPU"
    sc.cycles.samples, sc.cycles.use_denoising = (int(job.get("samples", 24)) if preset["samples"] is None else min(int(job.get("samples", 24)), preset["samples"])), True
    sc.render.resolution_x, sc.render.resolution_y = (int(v) for v in job["size"])
    sc.view_settings.view_transform, sc.view_settings.look, sc.view_settings.exposure = "AgX", "AgX - Base Contrast", -0.4
    times = {}
    for a in angles:
        pivot.rotation_euler = (0, 0, math.radians(-a))
        sc.render.filepath = str(out / f"a{a:03d}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        times[a] = round(time.time() - t, 1)
    print(json.dumps({"ok": True, "body": info, "garment_faces": cut, "quality": job.get("quality") or "final", "top_mode": "pattern" if pattern_ok else "wrap", "bottom_mode": "pattern" if jeans_pattern_ok else "wrap", "render_s": times, "total_s": round(time.time() - t_start, 1)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
