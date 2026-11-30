"""Engine test matrix (plan item 1, G-4/G-6): sex 2 x body 3 x pose 3 x garment mode, quick quality, with the garment-in-body penetration numbers from mh_render.py.

    MH_DATA=<makehuman/data> python scripts/engine_matrix.py [--ci] [--out DIR] [--json FILE]

Per case: ok, garment faces, tee/jeans penetration (pen_frac = share of garment vertices more than 1 mm inside the body, pen_max_cm = the deepest one), seconds.
--ci runs three representative cases only. Exit 1 when a case fails or exceeds a PEN_* limit. It judges numbers, never looks.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "mh_render.py"
BODIES = {
    "f162": {"sex": "female", "measurements": None},
    "f175": {"sex": "female", "measurements": {"height_cm": 175, "chest_cm": 96, "waist_cm": 78, "hips_cm": 104}},
    "m176": {"sex": "male", "measurements": {"height_cm": 176, "chest_cm": 98, "waist_cm": 82, "hips_cm": 97}},
}
POSES = ["standing", "walking", "sitting"]
# REGRESSION limits (preview quality, tee cloth quality 8): measured worst 6.3 cm deep (175 cm woman) / 2.9 % of vertices for the pattern tee (was 9.3 cm at cloth quality 5), trousers 3.5 % / 0.6 cm.
# TARGET (the engine plan's goal, tighten the limits to it as fixes land): tee <= 1.5 cm / 3 %, trousers <= 0.5 cm / 1 %.
PEN_FRAC_MAX = {"tee": 0.05, "jeans": 0.05}
PEN_CM_MAX = {"tee": 6.5, "jeans": 1.0}


def cases(ci: bool):
    allc = [(b, p, m) for b in BODIES for p in POSES for m in ("wrap", "pattern") if not (m == "pattern" and p == "sitting")]   # patterns exist for standing/walking only
    return [("f162", "standing", "pattern"), ("m176", "walking", "wrap"), ("f175", "sitting", "wrap")] if ci else allc


def run(name: str, pose: str, mode: str, root: Path) -> dict:
    out = root / f"{name}_{pose}_{mode}"
    out.mkdir(parents=True, exist_ok=True)
    job = {**BODIES[name], "garments": ["top", "bottom"], "pose": pose, "angles": [0], "size": [216, 384], "samples": 4, "quality": "preview", "top_mode": mode, "out_dir": str(out)}
    t = time.time()
    proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(job), capture_output=True, text=True, timeout=900, check=False)
    row = {"case": f"{name}/{pose}/{mode}", "ok": False, "seconds": round(time.time() - t, 1), "problems": []}
    if proc.returncode != 0:
        row["problems"].append(f"exit {proc.returncode}: {proc.stderr[-200:]}")
        return row
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    g = info["garment_faces"]
    row["ok"] = True
    row.update({k: g.get(k) for k in ("tee", "jeans", "tee_pen_frac", "tee_pen_max_cm", "jeans_pen_frac", "jeans_pen_max_cm")})
    for k in ("tee", "jeans"):
        if g.get(k + "_pen_frac", 0) > PEN_FRAC_MAX[k]:
            row["problems"].append(f"{k} pen_frac {g[k + '_pen_frac']} > {PEN_FRAC_MAX[k]}")
        if g.get(k + "_pen_max_cm", 0) > PEN_CM_MAX[k]:
            row["problems"].append(f"{k} pen_max {g[k + '_pen_max_cm']} cm > {PEN_CM_MAX[k]}")
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ci", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--json")
    a = ap.parse_args()
    root = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="engine_matrix_"))
    rows = []
    for name, pose, mode in cases(a.ci):
        row = run(name, pose, mode, root)
        rows.append(row)
        print(("PASS " if row["ok"] and not row["problems"] else "FAIL ") + f"{row['case']}  tee pen {row.get('tee_pen_frac')}/{row.get('tee_pen_max_cm')} cm  jeans pen {row.get('jeans_pen_frac')}/{row.get('jeans_pen_max_cm')} cm  {row['seconds']} s" + ("" if not row["problems"] else "  " + "; ".join(row["problems"])), flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = [r for r in rows if not r["ok"] or r["problems"]]
    print(f"MATRIX {len(rows) - len(bad)}/{len(rows)} cases within limits")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
