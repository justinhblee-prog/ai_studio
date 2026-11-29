"""E-0b step 2: a contact sheet of the app's five poses on the MakeHuman body (front and side), rendered with headless Blender (PyPI `bpy`, Python 3.11) - offline engine tool.

    MH_DATA=<makehuman/data> python scripts/mh_pose_sheet.py --sex female --out C:/abs/path/poses [--samples 24]

Writes one PNG per pose and view plus ``sheet.png``'s parts; the arrangement is left to the caller (Pillow). Output paths must be absolute.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

from app import mh_body, mh_rig, pose_rig  # noqa: E402


def _scene(samples: int, size: tuple[int, int]) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = size
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.78, 0.77, 0.8, 1)
    bg.inputs["Strength"].default_value = 0.6
    for name, loc, energy in (("key", (2.0, -2.5, 3.0), 400), ("fill", (-2.5, -1.5, 1.5), 120)):
        light = bpy.data.objects.new(name, bpy.data.lights.new(name, "AREA"))
        light.data.energy, light.data.size = energy, 2.0
        light.location = loc
        sc.collection.objects.link(light)
        d = Vector((0, 0, 1.0)) - light.location
        light.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    floor = bpy.data.objects.new("floor", bpy.data.meshes.new("floor"))
    floor.data.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    mat = bpy.data.materials.new("floor")
    mat.diffuse_color = (0.72, 0.72, 0.74, 1)
    floor.data.materials.append(mat)
    sc.collection.objects.link(floor)


def _mesh(verts: np.ndarray, tris: np.ndarray, floor_z: float) -> bpy.types.Object:
    """MakeHuman axes (x right, y up, z to viewer, decimetres) -> Blender (x, -z, y) metres, standing on z = 0 (the lowest vertex sits on the floor)."""
    pts = [(float(x) * 0.1, float(-z) * 0.1, float(y) * 0.1 - floor_z) for x, y, z in verts]
    mesh = bpy.data.meshes.new("body")
    mesh.from_pydata(pts, [], tris.tolist())
    mesh.update()
    for p in mesh.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new("body", mesh)
    mat = bpy.data.materials.new("skin")
    mat.diffuse_color = (0.80, 0.58, 0.46, 1)
    mat.use_nodes = True
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.80, 0.58, 0.46, 1)
    mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.55
    ob.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sex", default="female", choices=["female", "male"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=24)
    ap.add_argument("--poses", default=",".join(pose_rig.POSES))
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else None)
    out = Path(a.out)
    if not out.is_absolute():
        raise SystemExit("--out must be an absolute path")
    out.mkdir(parents=True, exist_ok=True)
    data = mh_body.BodyData.load()
    rest, _ = mh_body.build(data, a.sex)
    rig = mh_rig.Rig.load(data, rest)
    floor_z = float(rest[np.unique(data.tris)][:, 1].min()) * 0.1
    for pose in a.poses.split(","):
        posed = rig.skin(rest, pose_rig.POSE_DEGREES[pose])
        for view, yaw in (("front", 0.0), ("side", 90.0)):
            _scene(a.samples, (384, 512))
            _mesh(posed, data.tris, floor_z)
            sc = bpy.context.scene
            cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
            cam.data.lens = 70
            sc.collection.objects.link(cam)
            sc.camera = cam
            r, h = 5.2, 0.95
            cam.location = (r * math.sin(math.radians(yaw)), -r * math.cos(math.radians(yaw)), h)
            cam.rotation_euler = (Vector((0, 0, h)) - cam.location).to_track_quat("-Z", "Y").to_euler()
            sc.render.filepath = str(out / f"{a.sex}_{pose}_{view}.png")
            bpy.ops.render.render(write_still=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
