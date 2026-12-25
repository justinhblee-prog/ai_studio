#!/usr/bin/env python3
"""Which ones of the library models are full-body (site/assets/lib.js, 2026-12-25).

Every ``kind:'model'`` entry carries ``shot``: what the picture frames.

  * ``full``     head to feet, standing (전신) - the only ones a virtual try-on or the 3D workroom can wear
  * ``half``     seated / waist-up pictures (상반신)
  * ``portrait`` bust / face close-ups (프로필)

The ChatGPT photo models (cg0..cg17) keep only cg11 서하 and cg16 세나 as full-body; the other 16 stay in the
library (Character Studio, thumbnails, an announcer) with their label. The three illustrated cards m3, m4, m5
(리아, 은빛, 유나) are portraits too.

Full-body models are listed first: ``AISLIB.sortModels`` orders full -> half -> portrait -> unknown (uploaded
models and renders), keeping the original order inside a group; ``AISLIB.shotTag`` gives the label for the
non-full ones. The try-on model drawer (L.picker list) and the library grid (L.mount items) both use them.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = (ROOT / "site" / "assets" / "lib.js").read_text(encoding="utf-8")

SINGLE = re.compile(r"add\(\{id:'([a-z]+\d+)',kind:'model',shot:'(full|half|portrait)'")
CARD = re.compile(r"\['([a-z0-9-]+)','[^']+','[^']+','[^']+','[^']+','[^']+','(full|half|portrait)'\]")

single = SINGLE.findall(LIB)
cards = CARD.findall(LIB)
shots: dict[str, str] = {mid: shot for mid, shot in single}
assert len(single) == 58, f"expected 58 single-line model entries with shot, found {len(single)}"
assert len(cards) == 6, f"expected the 6 card models (m0..m5) with shot, found {len(cards)}"
for i, (_name, shot) in enumerate(cards):
    shots[f"m{i}"] = shot

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        failures.append(message)


check(len(shots) == 64, f"expected 64 models (58 + 6 cards), found {len(shots)}")
check(len(shots) == len(single) + len(cards), "a model id is listed twice")

counts = {"full": 0, "half": 0, "portrait": 0}
for shot in shots.values():
    counts[shot] += 1
check(counts == {"full": 45, "half": 5, "portrait": 14}, f"unexpected shot counts: {counts}")

# The ChatGPT photo models: only 서하(cg11) and 세나(cg16) are true full-body studio pictures.
for i in range(18):
    mid = f"cg{i}"
    want_full = mid in {"cg11", "cg16"}
    check(mid in shots, f"{mid}: the ChatGPT photo model is missing")
    check((shots.get(mid) == "full") == want_full, f"{mid}: shot is {shots.get(mid)}, expected full={want_full}")
check(shots.get("cg11") == "full" and shots.get("cg16") == "full", "cg11 서하 / cg16 세나 must be full")

# The 3 illustrated cards (리아, 은빛, 유나) are bust pictures, the other 3 are full-body.
for mid, want in (("m0", "full"), ("m1", "full"), ("m2", "full"), ("m3", "portrait"), ("m4", "portrait"), ("m5", "portrait")):
    check(shots.get(mid) == want, f"{mid}: shot is {shots.get(mid)}, expected {want}")

# Every other built-in model (cw*, mh*, mf*, mm*, ma*) is a full-body studio picture.
for mid, shot in shots.items():
    if mid.startswith("cg") or mid.startswith("m") and len(mid) == 2:
        continue
    check(shot == "full", f"{mid}: expected full, got {shot}")

# Helpers and their use in both model lists.
for token in (
    "SHOTK={full:0,half:1,portrait:2}",
    "L.shotLabel=function(x)",
    "L.shotTag=function(x)",
    "L.sortModels=function(a)",
    "return kd==='model'?L.sortModels(a):a",
    "return tab==='model'?L.sortModels(a):a",
    "em class=\"pk-shot\"",
    "em class=\"shot\"",
):
    check(token in LIB, f"lib.js is missing {token}")

if failures:
    for line in failures:
        print("FAIL", line)
    raise SystemExit(1)
print(
    "Model shot contract: 64 models (45 full · 5 half · 14 portrait), "
    "cg11 서하 · cg16 세나 full, full first + labels in picker and library PASS"
)
