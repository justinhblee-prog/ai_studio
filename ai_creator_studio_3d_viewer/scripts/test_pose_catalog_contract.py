#!/usr/bin/env python3
"""The pose catalogue in the static site: the women's 15 and the men's 15 (2026-12-18).

The catalogue lives in ``site/assets/lib.js`` (AISLIB) because the workrooms run without a server; the same file builds the
English pose sentence that travels with the request (``prompt``), so this test reads the real file instead of a copy:

  * 15 poses tagged ``g:'f'`` and 15 tagged ``g:'m'``, each with a Korean label, an English label, a drawing and the English
    instruction the person wrote (the sentence that goes into the prompt),
  * one shared look rule (3:2, luxury campaign photography, Hasselblad + 85mm, soft studio light, neutral backdrop,
    natural skin, no text),
  * the gender answer splits the pose list (poses are filtered like models and garments),
  * the workrooms use the catalogue: try-on sends the pose sentence inside the 500-character ``prompt`` the server accepts,
    the character studio adds it to its prompt, and the 3D studio lists only the poses of the chosen gender.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = (ROOT / "site" / "assets" / "lib.js").read_text(encoding="utf-8")

ENTRY = re.compile(
    r"\['(p[fm]\d\d)','([^']+)','([^']+)','([^']+)','([a-z]+)',([01])\]"
)
entries = ENTRY.findall(LIB)

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        failures.append(message)


women = [e for e in entries if e[0].startswith("pf")]
men = [e for e in entries if e[0].startswith("pm")]

check(len(women) == 15, f"expected 15 women's poses, found {len(women)}")
check(len(men) == 15, f"expected 15 men's poses, found {len(men)}")
check(len({e[0] for e in entries}) == len(entries), "pose ids must be unique")

for pid, ko, en, directive, glyph, full in entries:
    check(bool(re.search(r"[가-힣]", ko)), f"{pid}: the Korean label is missing")
    check(len(en) > 2 and en.isascii(), f"{pid}: the English label is missing")
    check(directive.endswith(".") and len(directive) > 40, f"{pid}: the English pose sentence looks empty")
    check(directive.isascii(), f"{pid}: the pose sentence must be English (it is sent to the image provider)")
    check(full in {"0", "1"}, f"{pid}: fullbody flag must be 0 or 1")
    check(re.search(rf"\n {glyph}:'", LIB) is not None, f"{pid}: the pose drawing '{glyph}' is not defined")

# The two lists must not be the same 15 sentences (a woman's "her" and a man's "his" differ), and each list must cover the
# shapes the person asked for.
women_text = " ".join(e[3] for e in women)
men_text = " ".join(e[3] for e in men)
for phrase in ("contrapposto", "mid-stride", "trouser pockets", "over her shoulder", "high stool", "concrete pillar",
               "low crouch", "sunglasses", "blazer over one shoulder", "motion blur", "low angle", "turtleneck",
               "studio bench", "collarbone", "headphones"):
    check(phrase in women_text, f"women's poses: '{phrase}' is missing")
for phrase in ("contrapposto", "mid-stride", "trouser pockets", "his jawline", "high stool", "concrete studio pillar",
               "low crouch", "chin or collarbone", "coat over one shoulder", "motion blur", "low angle", "collar",
               "low studio bench", "sunglasses"):
    check(phrase in men_text, f"men's poses: '{phrase}' is missing")
check(women_text != men_text, "the women's and the men's lists must differ")

check(" her " in women_text and " his " in men_text, "the sentences must address the model's gender (her / his)")

# One look rule shared by the 30 poses.
for token in ("3:2", "4K UHD", "luxury high-fashion", "Hasselblad", "85mm", "diffused", "neutral studio backdrop",
              "natural skin texture", "no text or numbers"):
    check(token in LIB, f"the shared look rule is missing '{token}'")

# The gender answer now splits poses as well.
gender_ok = re.search(r"function genderOk\(x,kd\)\{(.*?)\n", LIB)
check(gender_ok is not None, "genderOk not found")
check(gender_ok is not None and "x.kind==='pose'" in gender_ok.group(1), "poses are not filtered by gender")

# Helpers the workrooms call.
for name in ("L.posesFor=", "L.poseDirective=", "L.posePrompt=", "L.buildPrompt=", "L.poseEngine="):
    check(name in LIB, f"{name} is missing from the library")
check("lim=o.limit||0" in LIB and "t.length<=lim" in LIB and "a[i].slice(0,room)" in LIB, "buildPrompt must keep the server's length limit")

# The old nine poses stay (nothing is taken away from the existing workrooms).
for old in ("id:'s0'", "id:'s1'", "id:'s8'"):
    check(old in LIB, f"the existing pose {old} disappeared")

# Workrooms wired to the catalogue.
tryon = (ROOT / "site" / "ko" / "tryon-studio.html").read_text(encoding="utf-8")
tryon_en = (ROOT / "site" / "en" / "tryon-studio.html").read_text(encoding="utf-8")
character = (ROOT / "site" / "ko" / "character-studio.html").read_text(encoding="utf-8")
character_en = (ROOT / "site" / "en" / "character-studio.html").read_text(encoding="utf-8")
studio3d = (ROOT / "site" / "ko" / "studio-3d.html").read_text(encoding="utf-8")
photo = (ROOT / "site" / "ko" / "studio.html").read_text(encoding="utf-8")
photo_en = (ROOT / "site" / "en" / "studio.html").read_text(encoding="utf-8")

for page, name in ((tryon, "ko/tryon-studio"), (tryon_en, "en/tryon-studio")):
    check("AISLIB.poseDirective" in page, f"{name}: the pose sentence is not used")
    check("AISLIB.buildPrompt" in page, f"{name}: the prompt is not built through buildPrompt")
    check("{limit:500" in page, f"{name}: the try-on prompt must stay inside the server's 500 characters")
    check("AISLIB.poseEngine" in page, f"{name}: the local pose pass does not know the new poses")
for page, name in ((character, "ko/character-studio"), (character_en, "en/character-studio")):
    check("AISLIB.posePrompt" in page, f"{name}: the chosen pose sentence is not added to the prompt")
check("AISLIB.posesFor" in studio3d, "ko/studio-3d: the pose list is not split by gender")
for page, name in ((photo, "ko/studio"), (photo_en, "en/studio")):
    check("AISLIB.posePrompt" in page, f"{name}: choosing a pose does not write its instruction into the AI request box")
    check("it.kind==='pose'" in page, f"{name}: a pose picture must not be loaded into the photo as an image")

if failures:
    for line in failures:
        print("FAIL", line)
    raise SystemExit(1)
print(f"Pose catalogue contract: {len(women)} women's + {len(men)} men's poses, one look rule, gender split, workrooms wired PASS")
