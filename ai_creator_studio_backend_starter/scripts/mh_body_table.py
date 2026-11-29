"""E-0b step 1: the table 'typed measurements -> MakeHuman macro sliders' for a set of typical bodies and the own3d presets (offline tool; needs numpy and MakeHuman's CC0 data).

    MH_DATA=<makehuman/data> python scripts/mh_body_table.py --out mh_body_map.json [--md mh_body_map.md]

Every row says what was asked, what the solved body measures, the error per measurement and which sliders hit their end (= the request is outside what the macro targets reach).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import base_models, mh_body  # noqa: E402

TYPICAL = {
    "female_small": ("female", 152, 78, 60, 86), "female_tall": ("female", 180, 88, 68, 94), "female_curvy": ("female", 165, 100, 80, 110),
    "male_slim": ("male", 175, 90, 74, 92), "male_athletic": ("male", 182, 108, 82, 98), "male_large": ("male", 188, 116, 104, 112),
}


def rows() -> list[dict]:
    data = mh_body.BodyData.load()
    cases = {k: (s, {"height_cm": h, "chest_cm": c, "waist_cm": w, "hips_cm": p}) for k, (s, h, c, w, p) in TYPICAL.items()}
    cases.update({f"{sex}_average": (sex, dict(cm)) for sex, cm in mh_body.PRESET_CM.items()})        # the engine's own presets
    for sex in ("female", "male"):                      # the own3d stylised presets (app/base_models.py) as typed numbers
        c = base_models.preset_circumferences_cm(sex)
        cases[f"own3d_preset_{sex}"] = (sex, {"height_cm": base_models.PRESETS[sex]["height"] * 100, "chest_cm": c["chest"], "waist_cm": c["waist"], "hips_cm": c["hips"]})
    out = []
    for name, (sex, target) in cases.items():
        r = mh_body.solve(data, sex, target)
        out.append({"name": name, "sex": sex, "wanted": target, **r})
    return out


def markdown(table: list[dict]) -> str:
    lines = ["| body | wanted H/C/W/H cm | solved H/C/W/H cm | max error cm | sliders (height, weight, proportions, muscle) | at the end of range |", "|---|---|---|---|---|---|"]
    for r in table:
        w, m, s = r["wanted"], r["measured"], r["sliders"]
        lines.append(f"| {r['name']} | {w['height_cm']:.0f}/{w['chest_cm']:.0f}/{w['waist_cm']:.0f}/{w['hips_cm']:.0f} | {m['height_cm']:.0f}/{m['chest_cm']:.0f}/{m['waist_cm']:.0f}/{m['hips_cm']:.0f} | "
                     f"{r['max_abs_error_cm']:.2f} | {s['height']:.2f}, {s['weight']:.2f}, {s['proportions']:.2f}, {s['muscle']:.2f} | {', '.join(r['clamped']) or '-'} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="mh_body_map.json")
    ap.add_argument("--md")
    a = ap.parse_args()
    table = rows()
    Path(a.out).write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    md = markdown(table)
    if a.md:
        Path(a.md).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
