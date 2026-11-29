"""E-0b step 1 (answer 76): the new engine floor's BODY. MakeHuman's base mesh + macro targets (assets are CC0; the MakeHuman CODE is GPL and is NOT used here).

This module is an OFFLINE engine tool (needs numpy; the server does not import it). It answers one question the rest of the engine has to ask:
"for typed measurements (sex, height, chest, waist, hips in cm) which MakeHuman macro settings give that body?"  It does three things:

  1. ``macro_weights`` / ``apply_macros``: blend the base mesh with the macro target files exactly the way MakeHuman's macro modifiers combine them
     (gender x age x muscle x weight [x height | x proportions], ethnic targets x gender x age). Adults only (25-90 years; baby/child blends are not implemented).
  2. ``measure``: a tape-measure reading of the result - height, and the chest / waist / hip circumferences read from real cross-sections of the body surface at the same
     heights the own3d mannequin uses (shares of the height: hips 0.52, waist 0.60, chest 0.70), searched in a small window. Each circumference is the CONVEX-hull perimeter of the
     torso loop (what a tape measure does); arms are never counted because the torso is the loop nearest the body's centre line.
  3. ``solve``: damped Gauss-Newton on (height, weight, proportions, muscle) so that ``measure`` matches the typed numbers; reports the residual, and says when a request is
     outside what the macro targets can reach (the parameters are clamped to their range, never extrapolated).

What this is NOT: a statement about any real person (the targets are stylised population averages) and not a medical or sizing standard. Data comes from a directory the caller
names (``MH_DATA``: MakeHuman's ``makehuman/data`` with ``3dobjs/base.obj`` and ``targets/macrodetails``); the 116 MB of data is not stored in this repository.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

# Heights of the measuring rings as shares of the body height (feet = 0): the own3d body's own rings (app/base_models.py) and the search window around each.
RING_SHARE = {"hips": 0.52, "waist": 0.60, "chest": 0.70}      # the own3d body's own rings, for reference; the measurement below searches instead
RING_WINDOW = {"hips": (0.46, 0.56), "waist": (0.57, 0.68)}
UNITS_TO_CM = 10.0          # MakeHuman's base mesh is in decimetres


# The presets of the new floor (answer 81): typical bodies (cm) that the solver reaches to within 2 cm; typed measurements override any of the four numbers.
PRESET_CM = {"female": {"height_cm": 162, "chest_cm": 88, "waist_cm": 70, "hips_cm": 95}, "male": {"height_cm": 176, "chest_cm": 98, "waist_cm": 84, "hips_cm": 98}}


class BodyDataError(RuntimeError):
    pass


# ---------------------------------------------------------------- macro weights
def _three(v: float) -> tuple[float, float, float]:
    """(min, average, max) weights of a 0..1 slider whose middle (0.5) is 'average'."""
    v = min(1.0, max(0.0, v))
    if v < 0.5:
        return 1.0 - 2.0 * v, 2.0 * v, 0.0
    return 0.0, 2.0 - 2.0 * v, 2.0 * v - 1.0


def age_to_slider(age_years: float) -> float:
    """25 years -> 0.5 (the 'young' target), 90 years -> 1.0 ('old'). Younger than 25 is refused: the child blends are not implemented."""
    if not 25.0 <= age_years <= 90.0:
        raise ValueError("age_years must be 25..90 (baby/child blends are not implemented)")
    return 0.5 + (age_years - 25.0) / 65.0 * 0.5


def macro_weights(sex_male: float, age_years: float, muscle: float, weight: float, height: float, proportions: float, ethnic: tuple[float, float, float] = (1 / 3, 1 / 3, 1 / 3)
                  ) -> dict[str, float]:
    """{target file path relative to targets/macrodetails: weight} for the non-zero targets. Sliders are 0..1 (0.5 = average); ``sex_male`` 0 = female .. 1 = male;
    ``proportions`` 0 = 'uncommon' .. 0.5 neutral .. 1 = 'ideal'; ``ethnic`` = (african, asian, caucasian), normalised to sum 1."""
    a = age_to_slider(age_years)
    old = (a - 0.5) / 0.5
    ages = {"young": 1.0 - old, "old": old}
    sexes = {"female": 1.0 - sex_male, "male": sex_male}
    mus = dict(zip(("minmuscle", "averagemuscle", "maxmuscle"), _three(muscle)))
    wgt = dict(zip(("minweight", "averageweight", "maxweight"), _three(weight)))
    hgt = dict(zip(("minheight", None, "maxheight"), _three(height)))
    prop = {"uncommonproportions": max(0.0, 1.0 - 2.0 * proportions), "idealproportions": max(0.0, 2.0 * proportions - 1.0)}
    total = sum(ethnic) or 1.0
    eth = dict(zip(("african", "asian", "caucasian"), (e / total for e in ethnic)))
    out: dict[str, float] = {}

    def add(path: str, w: float) -> None:
        if w > 1e-9:
            out[path] = out.get(path, 0.0) + w

    for s, sw in sexes.items():
        for ag, aw in ages.items():
            if sw * aw <= 0:
                continue
            for e, ew in eth.items():
                add(f"{e}-{s}-{ag}.target", ew * sw * aw)
            for m, mw in mus.items():
                for w_, ww in wgt.items():
                    base = sw * aw * mw * ww
                    if base <= 0:
                        continue
                    add(f"universal-{s}-{ag}-{m}-{w_}.target", base)
                    for h, hw in hgt.items():
                        if h:
                            add(f"height/{s}-{ag}-{m}-{w_}-{h}.target", base * hw)
                    for p, pw in prop.items():
                        add(f"proportions/{s}-{ag}-{m}-{w_}-{p}.target", base * pw)
    return out


# ---------------------------------------------------------------- data
@dataclass
class BodyData:
    """The base mesh (decimetres), its triangles (the 'body' group only, no helper geometry) and a cache of parsed targets."""
    root: Path
    verts: np.ndarray
    tris: np.ndarray
    quads: dict[str, list[list[int]]] = field(default_factory=dict)      # the faces of EVERY obj group (body, eyes, hair, ...) as they are in base.obj, for renderers
    _targets: dict[str, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)

    @classmethod
    def load(cls, root: str | os.PathLike[str] | None = None) -> "BodyData":
        root = Path(root or os.environ.get("MH_DATA", ""))
        obj = root / "3dobjs" / "base.obj"
        if not obj.is_file():
            raise BodyDataError(f"MakeHuman data not found: {obj} (set MH_DATA to MakeHuman's makehuman/data directory)")
        verts: list[list[float]] = []
        tris: list[list[int]] = []
        quads: dict[str, list[list[int]]] = {}
        group = None
        with open(obj, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("v "):
                    verts.append([float(x) for x in line.split()[1:4]])
                elif line.startswith("g "):
                    group = line.split()[1]
                elif line.startswith("f "):
                    idx = [int(t.split("/")[0]) - 1 for t in line.split()[1:]]
                    quads.setdefault(group or "", []).append(idx)
                    if group == "body":
                        for k in range(1, len(idx) - 1):          # fan: quads -> two triangles
                            tris.append([idx[0], idx[k], idx[k + 1]])
        if not tris:
            raise BodyDataError("base.obj has no 'body' group")
        return cls(root, np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int64), quads)

    def target(self, rel: str) -> tuple[np.ndarray, np.ndarray]:
        if rel not in self._targets:
            path = self.root / "targets" / "macrodetails" / rel
            if not path.is_file():
                raise BodyDataError(f"missing macro target: {rel}")
            idx, delta = [], []
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    if not line.strip() or line[0] == "#":
                        continue
                    p = line.split()
                    idx.append(int(p[0]))
                    delta.append([float(p[1]), float(p[2]), float(p[3])])
            self._targets[rel] = (np.asarray(idx, dtype=np.int64), np.asarray(delta, dtype=np.float64).reshape(-1, 3))
        return self._targets[rel]


def apply_macros(data: BodyData, weights: dict[str, float]) -> np.ndarray:
    """The base mesh plus every weighted target, (N, 3) in MakeHuman axes (x right, y UP, z toward the viewer), decimetres."""
    v = data.verts.copy()
    for rel, w in weights.items():
        idx, delta = data.target(rel)
        v[idx] += w * delta
    return v


# ---------------------------------------------------------------- measuring
def slice_loops(verts: np.ndarray, tris: np.ndarray, y: float) -> list[np.ndarray]:
    """Closed loops of the surface cut by the plane height == y: a list of (k, 2) arrays of (x, z). Pure numpy + a dict walk."""
    yy = verts[tris, 1] - y
    sign = yy > 0
    cut = (sign.any(axis=1)) & (~sign.all(axis=1))
    segs: list[tuple[tuple[int, int], tuple[int, int], np.ndarray, np.ndarray]] = []
    pts_cache: dict[tuple[int, int], np.ndarray] = {}

    def edge_point(a: int, b: int) -> np.ndarray:
        key = (a, b) if a < b else (b, a)
        if key not in pts_cache:
            va, vb = verts[a], verts[b]
            t = (y - va[1]) / (vb[1] - va[1])
            pts_cache[key] = np.array([va[0] + t * (vb[0] - va[0]), va[2] + t * (vb[2] - va[2])])
        return pts_cache[key]

    adj: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for tri in tris[cut]:
        crossing = []
        for i in range(3):
            a, b = int(tri[i]), int(tri[(i + 1) % 3])
            if (verts[a, 1] > y) != (verts[b, 1] > y):
                crossing.append((a, b) if a < b else (b, a))
        if len(crossing) == 2:
            e0, e1 = crossing
            adj.setdefault(e0, []).append(e1)
            adj.setdefault(e1, []).append(e0)
    seen: set[tuple[int, int]] = set()
    loops: list[np.ndarray] = []
    for start in adj:
        if start in seen:
            continue
        chain, cur, prev = [], start, None
        while cur not in seen:
            seen.add(cur)
            chain.append(edge_point(*cur))
            nxt = [n for n in adj[cur] if n != prev and n not in seen]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
        if len(chain) >= 3:
            loops.append(np.asarray(chain))
    return loops


def hull_perimeter(pts: np.ndarray) -> float:
    """Perimeter of the convex hull of (k, 2) points (Andrew's monotone chain)."""
    p = sorted(map(tuple, pts.tolist()))
    if len(p) < 3:
        return 0.0

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for q in p:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
            lower.pop()
        lower.append(q)
    upper: list[tuple[float, float]] = []
    for q in reversed(p):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
            upper.pop()
        upper.append(q)
    hull = lower[:-1] + upper[:-1]
    return float(sum(np.hypot(hull[i][0] - hull[(i + 1) % len(hull)][0], hull[i][1] - hull[(i + 1) % len(hull)][1]) for i in range(len(hull))))


def torso_perimeter(verts: np.ndarray, tris: np.ndarray, y: float) -> float:
    """Convex-hull perimeter (same units as ``verts``) of the loop nearest the body's centre line at height y; 0.0 if the plane misses the body."""
    loops = slice_loops(verts, tris, y)
    if not loops:
        return 0.0
    loop = min(loops, key=lambda L: abs(float(L[:, 0].mean())) - 1e-6 * len(L))      # the torso: centred on x = 0 (arms/legs are off to the side); ties go to the longer loop
    return hull_perimeter(loop)


def armpit_share(data: BodyData, verts: np.ndarray, y0: float, height: float) -> float:
    """Height (share of the body height) where the arms fuse with the torso: the lowest level above the waist at which the cross-section is ONE loop. Above it a tape would
    run over the shoulders, so the chest is read just below it."""
    for s in np.arange(0.62, 0.86, 0.01):
        if len(slice_loops(verts, data.tris, y0 + float(s) * height)) == 1:
            return float(s)
    return 0.80


CHEST_BELOW_ARMPIT = 0.015      # share of the height under the armpit where the chest is read (about the fullest part of the bust / chest)


def measure(data: BodyData, verts: np.ndarray, steps: int = 7) -> dict[str, Any]:
    """{height_cm, chest_cm, waist_cm, hips_cm, ring_y_share}. Hips: the maximum of the torso perimeter in its window; waist: the minimum between hips and the armpit;
    chest: the perimeter CHEST_BELOW_ARMPIT under the armpit (where the arm loops fuse into the torso)."""
    body = verts[np.unique(data.tris)]
    y0, y1 = float(body[:, 1].min()), float(body[:, 1].max())
    height = y1 - y0
    arm = armpit_share(data, verts, y0, height)
    out: dict[str, Any] = {"height_cm": round(height * UNITS_TO_CM, 2), "ring_y_share": {}}

    def at(share: float) -> float:
        return torso_perimeter(verts, data.tris, y0 + share * height)

    hip_best = max(((at(float(s)), float(s)) for s in np.linspace(*RING_WINDOW["hips"], steps)), key=lambda t: t[0])
    lo, hi = RING_WINDOW["waist"]
    waist_best = min(((at(float(s)), float(s)) for s in np.linspace(lo, min(hi, arm - 0.04), steps) if at(float(s)) > 0), key=lambda t: t[0])
    chest_share = arm - CHEST_BELOW_ARMPIT
    chest_best = (at(chest_share), chest_share)
    for name, (per, share) in (("hips", hip_best), ("waist", waist_best), ("chest", chest_best)):
        if per <= 0:
            raise BodyDataError(f"no cross-section found for the {name} ring")
        out[f"{name}_cm"] = round(per * UNITS_TO_CM, 2)
        out["ring_y_share"][name] = round(share, 3)
    out["ring_y_share"]["armpit"] = round(arm, 3)
    return out


# ---------------------------------------------------------------- solving
PARAMS = ("height", "weight", "proportions", "muscle")


def build(data: BodyData, sex: str, age_years: float = 25.0, ethnic: tuple[float, float, float] = (1 / 3, 1 / 3, 1 / 3), **sliders: float) -> tuple[np.ndarray, dict[str, float]]:
    """The mesh and the weights for sex ('female'|'male') and slider values (height, weight, proportions, muscle; default 0.5 each)."""
    if sex not in ("female", "male"):
        raise ValueError("sex must be 'female' or 'male'")
    s = {k: 0.5 for k in PARAMS}
    s.update(sliders)
    w = macro_weights(1.0 if sex == "male" else 0.0, age_years, s["muscle"], s["weight"], s["height"], s["proportions"], ethnic)
    return apply_macros(data, w), w


def solve(data: BodyData, sex: str, target: dict[str, float], age_years: float = 25.0, ethnic: tuple[float, float, float] = (1 / 3, 1 / 3, 1 / 3),
          iterations: int = 12, free: tuple[str, ...] = PARAMS) -> dict[str, Any]:
    """Slider values (0..1) whose body measures ``target`` = {height_cm, chest_cm, waist_cm, hips_cm} (any subset). Returns
    {sliders, measured, error_cm: {name: measured - wanted}, max_abs_error_cm, clamped: [sliders at 0 or 1], iterations}."""
    keys = [k for k in ("height_cm", "chest_cm", "waist_cm", "hips_cm") if k in target]
    if not keys:
        raise ValueError("target needs at least one of height_cm, chest_cm, waist_cm, hips_cm")
    x = {k: 0.5 for k in PARAMS}

    def read(xv: dict[str, float]) -> np.ndarray:
        m = measure(data, build(data, sex, age_years, ethnic, **xv)[0])
        return np.array([m[k] for k in keys])

    want = np.array([float(target[k]) for k in keys])
    cur, used = read(x), 0
    for used in range(1, iterations + 1):
        res = cur - want
        if np.max(np.abs(res)) < 0.15:
            used -= 1
            break
        cols = []
        for p in free:
            step = 0.05 if x[p] < 0.95 else -0.05
            probe = dict(x)
            probe[p] = x[p] + step
            cols.append((read(probe) - cur) / step)
        jac = np.stack(cols, axis=1)
        lam = 1e-3 * np.eye(len(free))                                    # damped least squares: stable when two sliders move the same measurement
        delta = np.linalg.solve(jac.T @ jac + lam, -jac.T @ res)
        for p, d in zip(free, delta):
            x[p] = float(min(1.0, max(0.0, x[p] + float(np.clip(d, -0.3, 0.3)))))
        cur = read(x)
    m = measure(data, build(data, sex, age_years, ethnic, **x)[0])
    err = {k: round(float(m[k] - target[k]), 2) for k in keys}
    return {"sliders": {k: round(v, 4) for k, v in x.items()}, "measured": {k: m[k] for k in ("height_cm", "chest_cm", "waist_cm", "hips_cm")}, "error_cm": err,
            "max_abs_error_cm": max(abs(e) for e in err.values()), "clamped": [k for k, v in x.items() if v <= 0.0 or v >= 1.0], "iterations": used}
