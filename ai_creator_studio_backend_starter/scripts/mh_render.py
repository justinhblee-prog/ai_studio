"""E-0b 3+5: ONE render job for the new engine floor - MakeHuman body + the minimal outfit (tee, jeans, sneakers wrapped around the posed body) lit and rendered with headless Blender (Cycles).

Runs under a Python 3.11 that has PyPI `bpy`, numpy, pydantic and Pillow (the server's own Python cannot import bpy); the server starts it with ``app/render3d_blender.py``:

    python scripts/mh_render.py < job.json        # job = {sex, measurements|null, garments:[top|bottom], pose, angles:[..], size:[w,h], samples, out_dir}

Writes ``<out_dir>/a<angle:03d>.png`` for every angle and prints one JSON line (timings, the solved body). Needs MH_DATA (MakeHuman's makehuman/data, CC0 assets).
Method = the design window's prototype (e0_blender_scene.py): the body is posed first (``app/mh_rig.py``), then each garment is cut from the body surface, smoothed and shrink-wrapped OUTSIDE the
POSED body, so it follows any pose. Angles are made by turning camera and lights, never the body.
shortcut: the garments are a body-surface wrap (tight tee and jeans, no pattern pieces, no cloth simulation, hair = the short cap): upgrade with the pattern -> cloth step (E-0b 3b).
"""
from __future__ import annotations

import json
import math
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


def _material(name: str, colour, rough=0.5, sss=0.0, bump=0.0, scale=300.0, sheen=0.0):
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
    return m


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


def build_body(data: mh_body.BodyData, sex: str, measurements: dict | None):
    """(rest vertices, info) - the preset's four numbers overridden by whatever the caller typed; the solver clamps what the macro targets cannot reach."""
    target = dict(mh_body.PRESET_CM[sex])
    target.update({k: float(v) for k, v in (measurements or {}).items() if k in target})
    solved = mh_body.solve(data, sex, target)
    rest, _ = mh_body.build(data, sex, **solved["sliders"])
    return rest, {"wanted": target, "measured": solved["measured"], "max_abs_error_cm": solved["max_abs_error_cm"], "clamped": solved["clamped"]}


def main() -> int:
    job = json.load(sys.stdin)
    t_start = time.time()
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
    hair_faces = [f for f in data.quads["helper-hair"] if rest[f][:, 1].mean() > eye_top + 0.25 or (rest[f][:, 2].mean() < eye_z - 0.6 and rest[f][:, 1].mean() > eye_top - 0.2)]
    hair = _object("hair", hair_faces, posed, floor_z)
    _subsurf(hair)
    hair.data.materials.append(_material("hair", _linear(look["hair"]) if look.get("hair") is not None and look["hair"] >= 0 else (0.035, 0.022, 0.016), 0.32, sheen=0.6))

    # Garments are cut by BODY PART (from the skin weights: 0 torso/head, 1-2 arms, 3-4 legs) and by heights measured from this body's own joints, so a broad or short body gets the same cut.
    labels = mh_rig.part_labels(rig, len(rest))

    def joint_y(name: str) -> float:
        return float(rig.heads[rig.index[name]][1])

    collar, hem = joint_y("neck01") - 0.37, joint_y("upperleg01.L") - 0.26           # the tee: neck base down to just below the hip joint
    waist, ankle = joint_y("spine04") - 0.14, joint_y("foot.L")                       # jeans: waist down to just above the ankle; shoes: below the ankle joint

    def faces_where(pred):
        return [f for f in data.quads["body"] if pred(rest[f], int(np.bincount(labels[f]).argmax()))]

    shoulders = [rig.heads[rig.index[b]] for b in ("upperarm01.L", "upperarm01.R")]
    cut: dict[str, int] = {}                                                            # faces cut per garment: a regression check on the cutting rules (scripts/blender_selftest.py)
    if "top" in kinds:
        def tee(v, part):
            h = v[:, 1].mean()
            if part == 0:
                return hem < h < collar
            return part in (1, 2) and h < collar and min(float(np.linalg.norm(v.mean(axis=0) - s)) for s in shoulders) < 1.7      # sleeves: arm faces within 17 cm of a shoulder joint
        tee_faces = faces_where(tee)
        cut["tee"] = len(tee_faces)
        top = _object("tee", tee_faces, posed, floor_z)
        _wrap(top, body, 1.0, 14, 0.011, 0.0025)
        _subsurf(top)
        top.data.materials.append(_material("cotton", _linear(look["top"]) if look.get("top") is not None else (0.80, 0.79, 0.77), 0.85, 0, 0.25, 700, 0.5))
    if "bottom" in kinds:
        jeans_faces = faces_where(lambda v, part: part in (0, 3, 4) and ankle + 0.25 < v[:, 1].mean() < waist)
        shoe_faces = faces_where(lambda v, part: part in (3, 4) and v[:, 1].mean() < ankle)
        cut["jeans"], cut["shoes"] = len(jeans_faces), len(shoe_faces)
        jeans = _object("jeans", jeans_faces, posed, floor_z)
        _wrap(jeans, body, 0.8, 4, 0.007, 0.003)
        _subsurf(jeans)
        jeans.data.materials.append(_material("denim", _linear(look["bottom"]) if look.get("bottom") is not None else (0.012, 0.013, 0.018), 0.7, 0, 0.0))
        shoes = _object("shoes", shoe_faces, posed, floor_z)
        _wrap(shoes, body, 1.0, 6, 0.009, 0.004)
        _subsurf(shoes)
        shoes.data.materials.append(_material("leather", (0.82, 0.82, 0.80), 0.35, 0, 0.05, 300))

    if job.get("hair_style") == "strands":
        hair.data.materials.clear()
        hair.data.materials.append(_material("scalp", (0.02, 0.012, 0.009), 0.6))                       # a dark base so no skin shows between the strands
        cut["hair_strands"] = _strands(hair, body, bpy.data.objects.get("tee"), look["hair"] if look.get("hair") is not None and look["hair"] >= 0 else None, int(job.get("hair_strands", 6000)))

    floor = bpy.data.objects.new("floor", bpy.data.meshes.new("floor"))
    floor.data.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    floor.data.materials.append(_material("floor", (0.48, 0.47, 0.50), 0.9))
    sc.collection.objects.link(floor)
    world = bpy.data.worlds.new("w")
    sc.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.78, 0.77, 0.8, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.3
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
    sc.cycles.samples, sc.cycles.use_denoising = int(job.get("samples", 24)), True
    sc.render.resolution_x, sc.render.resolution_y = (int(v) for v in job["size"])
    sc.view_settings.view_transform, sc.view_settings.look, sc.view_settings.exposure = "AgX", "AgX - Base Contrast", -0.4
    times = {}
    for a in angles:
        pivot.rotation_euler = (0, 0, math.radians(-a))
        sc.render.filepath = str(out / f"a{a:03d}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        times[a] = round(time.time() - t, 1)
    print(json.dumps({"ok": True, "body": info, "garment_faces": cut, "render_s": times, "total_s": round(time.time() - t_start, 1)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
