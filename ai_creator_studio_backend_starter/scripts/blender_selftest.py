"""E-0b: the REAL render (scripts/mh_render.py, Blender + MakeHuman data) on a few bodies and poses, small and fast. Needs a Python 3.11 with bpy and MH_DATA set; CI runs it in its own job.

    MH_DATA=<makehuman/data> python scripts/blender_selftest.py [--keep DIR]

Checks, per case: the process succeeds and prints its JSON line; the garment cut counts are inside the range measured on the first working version (a broken cutting rule changes them by
hundreds of faces); every picture exists, is not blank and the 0 and 90 degree views differ. Exit 1 on the first failure. It judges geometry and files, never "does it look good".
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

SCRIPT = Path(__file__).resolve().parent / "mh_render.py"
RANGES = {"tee": (1400, 1900), "jeans": (1100, 1600), "shoes": (1700, 2400)}      # measured: 1620-1674 / 1332-1370 / 2080-2082 on four bodies and poses
CASES = [
    {"sex": "female", "measurements": None, "pose": "standing", "angles": [0, 90]},
    {"sex": "male", "measurements": {"height_cm": 190, "chest_cm": 100, "waist_cm": 80, "hips_cm": 96}, "pose": "walking", "angles": [0, 90]},
    {"sex": "female", "measurements": None, "pose": "sitting", "angles": [0]},
]


def run_case(case: dict, out: Path) -> list[str]:
    job = {**case, "garments": ["top", "bottom"], "size": [216, 384], "samples": 4, "out_dir": str(out)}
    proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(job), capture_output=True, text=True, timeout=900, check=False)
    if proc.returncode != 0:
        return [f"exit {proc.returncode}: {proc.stderr[-500:]}"]
    try:
        info = json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return ["no JSON line on stdout"]
    problems = [f"{k} faces {info['garment_faces'].get(k)} outside {lo}-{hi}" for k, (lo, hi) in RANGES.items() if not lo <= info["garment_faces"].get(k, 0) <= hi]
    images = {}
    for a in case["angles"]:
        path = out / f"a{a:03d}.png"
        if not path.is_file():
            problems.append(f"no picture for {a}")
            continue
        im = Image.open(path).convert("L")
        lo, hi = im.getextrema()
        if hi - lo < 40:
            problems.append(f"picture {a} is blank")
        images[a] = im
    if 0 in images and 90 in images and list(images[0].getdata()) == list(images[90].getdata()):
        problems.append("the 0 and 90 degree pictures are identical")
    return problems


def redness(path: Path) -> float:
    """Mean (R - G) over the picture: a red tee raises it clearly above the default white one."""
    px = list(Image.open(path).convert("RGB").getdata())
    return sum(r - g for r, g, _ in px) / len(px)


def run_look_case(root: Path) -> list[str]:
    """The ``look`` colours reach the picture: the same body with a red top is redder than with the default top."""
    base = {"sex": "female", "measurements": None, "pose": "standing", "angles": [0]}
    plain, red = root / "look_default", root / "look_red"
    for out in (plain, red):
        out.mkdir(parents=True, exist_ok=True)
    problems = run_case(base, plain) + run_case({**base, "look": {"skin": None, "hair": None, "top": 0xD01010, "bottom": None}}, red)
    if not problems and redness(red / "a000.png") < redness(plain / "a000.png") + 3:
        problems.append("a red top did not make the picture redder")
    return problems


def run_hair_case(root: Path) -> list[str]:
    """``hair_style: "strands"`` draws real strand hair: same body, the picture is not blank and clearly differs from the cap (strands fall past the shoulders)."""
    base = {"sex": "female", "measurements": None, "pose": "standing", "angles": [0]}
    cap, strands = root / "hair_cap", root / "hair_strands"
    for out in (cap, strands):
        out.mkdir(parents=True, exist_ok=True)
    problems = run_case(base, cap) + run_case({**base, "hair_style": "strands"}, strands)
    if not problems:
        a, b = Image.open(cap / "a000.png").convert("L"), Image.open(strands / "a000.png").convert("L")
        diff = sum(abs(x - y) for x, y in zip(a.getdata(), b.getdata())) / (a.width * a.height)
        if diff < 1.0:
            problems.append(f"strand hair barely changed the picture (mean difference {diff:.2f})")
    return problems


PATTERN_BODIES = [
    {"sex": "female", "measurements": None},
    {"sex": "male", "measurements": {"height_cm": 176, "chest_cm": 98, "waist_cm": 82, "hips_cm": 97}},
]


def run_pattern_case(root: Path) -> list[str]:
    """``top_mode: "pattern"`` (two flat panels sewn and draped, preview quality): the cloth settles on the body. Measured on the first working version (preview): tee 3523 faces, hem 0.53-0.55, top 0.86-0.87 of the body height.
    A shoulder 'wing' or a collapsed tee moves these by more than the ranges; the picture must differ from the wrap tee at 90 degrees."""
    problems: list[str] = []
    for i, body in enumerate(PATTERN_BODIES):
        wrap, pat = root / f"pat{i}_wrap", root / f"pat{i}_pattern"
        for out in (wrap, pat):
            out.mkdir(parents=True, exist_ok=True)
        base = {**body, "garments": ["top"], "pose": "standing", "angles": [90], "size": [216, 384], "samples": 4, "quality": "preview"}
        for mode, out in (("wrap", wrap), ("pattern", pat)):
            job = {**base, "top_mode": mode, "out_dir": str(out)}
            proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(job), capture_output=True, text=True, timeout=900, check=False)
            if proc.returncode != 0:
                return problems + [f"{body['sex']} {mode}: exit {proc.returncode}: {proc.stderr[-300:]}"]
            if mode == "pattern":
                info = json.loads(proc.stdout.strip().splitlines()[-1])
                g = info["garment_faces"]
                if info.get("top_mode") != "pattern":
                    problems.append(f"{body['sex']}: top_mode came back {info.get('top_mode')}")
                if not 3000 <= g.get("tee", 0) <= 4200:
                    problems.append(f"{body['sex']}: tee faces {g.get('tee')} outside 3000-4200")
                if not 0.45 <= g.get("tee_hem_frac", 0) <= 0.65:
                    problems.append(f"{body['sex']}: tee hem {g.get('tee_hem_frac')} outside 0.45-0.65")
                if not 0.80 <= g.get("tee_top_frac", 0) <= 0.92:
                    problems.append(f"{body['sex']}: tee top {g.get('tee_top_frac')} outside 0.80-0.92")
        a, b = Image.open(wrap / "a090.png").convert("L"), Image.open(pat / "a090.png").convert("L")
        if b.getextrema()[1] - b.getextrema()[0] < 40:
            problems.append(f"{body['sex']}: pattern picture is blank")
        if sum(abs(x - y) for x, y in zip(a.getdata(), b.getdata())) / (a.width * a.height) < 0.5:
            problems.append(f"{body['sex']}: pattern tee looks the same as the wrap tee")
    return problems


def run_pants_case(root: Path) -> list[str]:
    """``bottom_mode: "pattern"`` at preview quality (two sewn leg panels, about a minute): it is really used (no wrap fallback), the cloth closed on the body: penetration measured on the first working run
    was 0.5 % / 2.3 cm (woman) and 1.2 % / 4.0 cm (man)."""
    out = root / "pants_preview"
    out.mkdir(parents=True, exist_ok=True)
    job = {"sex": "female", "measurements": None, "garments": ["top", "bottom"], "pose": "standing", "angles": [0], "size": [216, 384], "samples": 4, "quality": "preview", "bottom_mode": "pattern", "out_dir": str(out)}
    proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(job), capture_output=True, text=True, timeout=900, check=False)
    if proc.returncode != 0:
        return [f"exit {proc.returncode}: {proc.stderr[-300:]}"]
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    g, problems = info["garment_faces"], []
    if info.get("bottom_mode") != "pattern":
        problems.append(f"bottom_mode came back {info.get('bottom_mode')} (the preview fell back to the wrap)")
    if g.get("jeans_pen_frac", 1) > 0.05 or g.get("jeans_pen_max_cm", 99) > 6.0:
        problems.append(f"trousers sink into the body: {g.get('jeans_pen_frac')} / {g.get('jeans_pen_max_cm')} cm")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", help="folder to keep the pictures in (default: a temporary one)")
    a = ap.parse_args()
    root = Path(a.keep) if a.keep else Path(tempfile.mkdtemp(prefix="blender_selftest_"))
    failed = 0
    for i, case in enumerate(CASES):
        out = root / f"case{i}"
        out.mkdir(parents=True, exist_ok=True)
        problems = run_case(case, out)
        failed += bool(problems)
        print(("FAIL " if problems else "PASS ") + f"{case['sex']} {case['pose']}" + ("" if not problems else ": " + "; ".join(problems)))
    problems = run_look_case(root)
    failed += bool(problems)
    print(("FAIL " if problems else "PASS ") + "look colours" + ("" if not problems else ": " + "; ".join(problems)))
    problems = run_hair_case(root)
    failed += bool(problems)
    print(("FAIL " if problems else "PASS ") + "strand hair" + ("" if not problems else ": " + "; ".join(problems)))
    problems = run_pattern_case(root)
    failed += bool(problems)
    print(("FAIL " if problems else "PASS ") + "pattern tee" + ("" if not problems else ": " + "; ".join(problems)))
    problems = run_pants_case(root)
    failed += bool(problems)
    print(("FAIL " if problems else "PASS ") + "pattern trousers (preview)" + ("" if not problems else ": " + "; ".join(problems)))
    print(f"SELFTEST {len(CASES) + 4 - failed}/{len(CASES) + 4} blender cases passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
