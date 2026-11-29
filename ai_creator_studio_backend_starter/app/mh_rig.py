"""E-0b step 2 (answer 76): MakeHuman's default rig (CC0, 163 bones, per-vertex weights) drives the new body in the app's five poses (M5: standing, walking, hand on hip, sitting, arms raised).

Offline engine tool (numpy; the server does not import it). It reuses the POSE DEGREES of ``app/pose_rig.py`` unchanged, so the old and the new floor show the same poses:
  * own joint names -> MakeHuman bones: shoulder = upperarm01, elbow = lowerarm01, wrist = wrist, hip = upperleg01, knee = lowerleg01, ankle = foot, pelvis = root, spine = spine04.
    The app's "right" (+x) is MakeHuman's ``.L`` (also +x); the names are mirrored here and nowhere else.
  * the MakeHuman rest pose is an A-pose (arms about 40 degrees out). The app's "standing" has the arms hanging, so every pose first adducts the arms by the measured rest angle
    minus ARM_HANG_DEG; the app's own shoulder angles are then applied on top (global axes at the joint, inherited by everything below, exactly like pose_rig).
  * linear blend skinning with MakeHuman's weights (numpy). Dual-quaternion / corrective skinning is a later step (E-4): this module MEASURES what linear blending does wrong.
Measured, not prevented: ``pose_report`` gives per pose the edge strain (candy-wrapper / pinching shows up as edges that shrink or stretch) and SELF CONTACT between body parts
(arm into torso, leg into leg, forearm into thigh): a vertex of one part counts as inside another part when its nearest vertex there has the part's outward normal pointing AWAY from it.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from app import pose_rig
from app.mh_body import BodyData, BodyDataError

# own joint -> MakeHuman bone (base name; ".L" is the app's right side, ".R" its left side)
JOINT_BONE = {"shoulder": "upperarm01", "elbow": "lowerarm01", "wrist": "wrist", "hip": "upperleg01", "knee": "lowerleg01", "ankle": "foot"}
CENTRE_BONE = {"pelvis": "root", "spine": "spine04"}
SIDE_SUFFIX = {"r": ".L", "l": ".R"}
ARM_HANG_DEG = 6.0              # a standing arm hangs this far from vertical (the app's standing pose has arms nearly straight down)


class Rig:
    """Bones in parent-first order with rest heads (decimetres, same space as the body vertices) and the (N, B) skin weight matrix."""

    def __init__(self, bones: list[str], parent: list[int], heads: np.ndarray, weights: np.ndarray) -> None:
        self.bones, self.parent, self.heads, self.weights = bones, parent, heads, weights
        self.index = {b: i for i, b in enumerate(bones)}

    @classmethod
    def load(cls, data: BodyData, rest_verts: np.ndarray) -> "Rig":
        """The rig fitted to a body: a joint sits at the mean of the vertices MakeHuman lists for it (so it follows the solved body shape)."""
        skel_path, weight_path = data.root / "rigs" / "default.mhskel", data.root / "rigs" / "default_weights.mhw"
        if not skel_path.is_file() or not weight_path.is_file():
            raise BodyDataError("MakeHuman rig files not found (rigs/default.mhskel, rigs/default_weights.mhw)")
        skel = json.loads(skel_path.read_text(encoding="utf-8"))
        wts = json.loads(weight_path.read_text(encoding="utf-8"))["weights"]
        bones: list[str] = []
        seen: set[str] = set()
        todo = dict(skel["bones"])
        while todo:                                                      # parents before children
            progressed = False
            for name in sorted(todo):
                par = todo[name]["parent"]
                if par is None or par in seen:
                    bones.append(name)
                    seen.add(name)
                    del todo[name]
                    progressed = True
                    break
            if not progressed:
                raise BodyDataError("the skeleton has a parent loop")
        idx = {b: i for i, b in enumerate(bones)}
        parent = [-1 if skel["bones"][b]["parent"] is None else idx[skel["bones"][b]["parent"]] for b in bones]
        heads = np.stack([rest_verts[skel["joints"][skel["bones"][b]["head"]]].mean(axis=0) for b in bones])
        weights = np.zeros((len(rest_verts), len(bones)))
        for bone, lst in wts.items():
            if bone in idx:
                for vi, w in lst:
                    weights[vi, idx[bone]] += w
        row = weights.sum(axis=1, keepdims=True)
        weights = np.divide(weights, row, out=np.zeros_like(weights), where=row > 0)
        return cls(bones, parent, heads, weights)

    # ------------------------------------------------------------ poses
    def _bone_rotations(self, pose: dict[str, tuple[float, float, float]]) -> dict[str, np.ndarray]:
        """{MakeHuman bone: 3x3 rotation} for an own-rig pose = {joint name like 'shoulder_r': (rx, ry, rz) degrees}, with the A-pose -> hanging-arms correction applied first."""
        rot: dict[str, np.ndarray] = {}
        for side, suffix in SIDE_SUFFIX.items():
            sign = 1.0 if side == "r" else -1.0
            up, low = self.heads[self.index["upperarm01" + suffix]], self.heads[self.index["lowerarm01" + suffix]]
            v = low - up
            angle = math.degrees(math.atan2(abs(v[0]), -v[1]))               # how far the rest arm is from hanging straight down (in the frontal plane)
            rot["upperarm01" + suffix] = _rot(0.0, 0.0, -sign * max(0.0, angle - ARM_HANG_DEG))
        for key, deg in pose.items():
            name, _, side = key.partition("_")
            if side:
                bone = JOINT_BONE.get(name)
                if bone is None:
                    continue                                                  # pose_rig joints that have no counterpart (none today) are ignored
                bone += SIDE_SUFFIX[side]
            else:
                bone = CENTRE_BONE.get(name)
                if bone is None:
                    continue
            own = _rot(*deg)
            rot[bone] = own @ rot.get(bone, np.eye(3))                        # the app's angles on top of the correction
        return rot

    def matrices(self, pose: dict[str, tuple[float, float, float]]) -> np.ndarray:
        """(B, 4, 4) skinning matrices: each bone rotates about its own rest head, inheriting its parent's motion."""
        rot = self._bone_rotations(pose)
        world = np.zeros((len(self.bones), 4, 4))
        for i, b in enumerate(self.bones):
            r = rot.get(b, np.eye(3))
            h = self.heads[i]
            local = np.eye(4)
            local[:3, :3] = r
            local[:3, 3] = h - r @ h
            world[i] = local if self.parent[i] < 0 else world[self.parent[i]] @ local
        return world

    def skin(self, verts: np.ndarray, pose: dict[str, tuple[float, float, float]]) -> np.ndarray:
        """Linear blend skinning of (N, 3) rest vertices."""
        m = self.matrices(pose)                                               # (B, 4, 4)
        hom = np.concatenate([verts, np.ones((len(verts), 1))], axis=1)       # (N, 4)
        per_bone = np.einsum("bij,nj->bni", m, hom)[:, :, :3]                 # (B, N, 3)
        return np.einsum("nb,bni->ni", self.weights, per_bone)


def _rot(rx: float, ry: float, rz: float) -> np.ndarray:
    """Rz * Ry * Rx in degrees: the same convention as pose_rig._rotation."""
    return np.array(pose_rig._rotation(rx, ry, rz), dtype=np.float64)


# ---------------------------------------------------------------- measuring a pose
def vertex_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    fn = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    n = np.zeros_like(verts)
    for k in range(3):
        np.add.at(n, tris[:, k], fn)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    return np.divide(n, ln, out=np.zeros_like(n), where=ln > 0)


def part_labels(rig: Rig, n_verts: int) -> np.ndarray:
    """A coarse part per vertex from its heaviest bone: 0 torso/head, 1 right arm (app side, +x), 2 left arm, 3 right leg, 4 left leg."""
    dom = rig.weights.argmax(axis=1)
    label = np.zeros(n_verts, dtype=np.int8)
    for i, b in enumerate(rig.bones):
        sel = dom == i
        if not sel.any():
            continue
        side = 0
        if b.endswith(".L"):
            side = 1
        elif b.endswith(".R"):
            side = 2
        is_arm = b.startswith(("upperarm", "lowerarm", "wrist", "finger", "metacarpal", "shoulder", "clavicle"))
        is_leg = b.startswith(("upperleg", "lowerleg", "foot", "toe", "pelvis"))
        if is_arm and side:
            label[sel] = side                                                 # 1 / 2
        elif is_leg and side:
            label[sel] = 2 + side                                             # 3 / 4
    return label


CONTACT_PAIRS = (("arm_r-torso", 1, 0), ("arm_l-torso", 2, 0), ("leg_r-leg_l", 3, 4), ("leg_l-leg_r", 4, 3), ("arm_r-leg_r", 1, 3), ("arm_l-leg_l", 2, 4))
CONTACT_DEPTH_DM = 0.02         # 2 mm: a vertex deeper than this inside another part counts


def self_contact(verts: np.ndarray, tris: np.ndarray, labels: np.ndarray) -> dict[str, int]:
    """Per pair (A into B): the number of A vertices that lie INSIDE part B by more than CONTACT_DEPTH_DM (their nearest B vertex's normal points away from them)."""
    normals = vertex_normals(verts, tris)
    out: dict[str, int] = {}
    parts = {k: np.where(labels == k)[0] for k in range(5)}
    for name, a, b in CONTACT_PAIRS:
        ia, ib = parts[a], parts[b]
        if not len(ia) or not len(ib):
            out[name] = 0
            continue
        pa, pb = verts[ia], verts[ib]
        count = 0
        for start in range(0, len(ia), 1500):                                 # blocks keep the distance matrix small
            chunk = pa[start:start + 1500]
            d2 = ((chunk[:, None, :] - pb[None, :, :]) ** 2).sum(axis=2)
            nearest = d2.argmin(axis=1)
            q = pb[nearest]
            depth = ((q - chunk) * normals[ib][nearest]).sum(axis=1)          # > 0: the point is behind B's outward normal = inside B
            near = np.sqrt(d2[np.arange(len(chunk)), nearest]) < 0.6          # only points within 6 cm of B can be inside it
            count += int(((depth > CONTACT_DEPTH_DM) & near).sum())
        out[name] = count
    return out


def edge_strain(rest: np.ndarray, posed: np.ndarray, tris: np.ndarray) -> dict[str, float]:
    """Edge length ratio posed/rest over every triangle edge: the 5th/50th/95th percentile and the extremes. Pinching (candy wrapper) shows as ratios far below 1."""
    e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    r0 = np.linalg.norm(rest[e[:, 0]] - rest[e[:, 1]], axis=1)
    r1 = np.linalg.norm(posed[e[:, 0]] - posed[e[:, 1]], axis=1)
    ok = r0 > 1e-6
    ratio = r1[ok] / r0[ok]
    p5, p50, p95 = np.percentile(ratio, [5, 50, 95])
    return {"min": round(float(ratio.min()), 3), "p5": round(float(p5), 3), "median": round(float(p50), 3), "p95": round(float(p95), 3), "max": round(float(ratio.max()), 3)}


def pose_report(data: BodyData, rig: Rig, rest: np.ndarray, poses: tuple[str, ...] = pose_rig.POSES) -> dict[str, Any]:
    """{pose: {strain, contact, height_cm}} for the app's five poses on this body."""
    sub = np.unique(data.tris)
    labels = part_labels(rig, len(rest))
    labels[np.setdiff1d(np.arange(len(rest)), sub)] = -1                         # helper geometry (joints, tights) is not the body surface
    out: dict[str, Any] = {}
    for p in poses:
        posed = rig.skin(rest, pose_rig.POSE_DEGREES[p])
        body = posed[sub]
        out[p] = {"strain": edge_strain(rest, posed, data.tris), "contact": self_contact(posed, data.tris, labels), "height_cm": round(float((body[:, 1].max() - body[:, 1].min()) * 10.0), 1)}
    return out
