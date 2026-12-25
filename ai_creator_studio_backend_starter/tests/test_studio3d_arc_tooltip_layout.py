"""PR #307: the 3D studio arc-ring labels (``.fz-arc .fz-ac small``) were squeezed, clipped and overlapped the next icon.

The dense ring rule in ``site/ko/studio-3d.html`` (``#dock-below`` / ``fz-arc-dense``) set ``right:calc(100% + 6px)`` while
the shared ``.fz-ac small`` rule in ``site/assets/style.css`` still set ``left:54px``. On an absolutely positioned small
box inside the 28px button that is over-constrained: width = 28 - 54 - 34 < 0 -> the black box collapsed to its 16px padding,
the nowrap text spilled out to the right and painted over the neighbouring ring icon (the screenshot bug).

The fix:
- the shared tooltip rule is self-consistent (left/right never both set), single line (``width:max-content; white-space:nowrap;
  height:auto; display:inline-block``) and placed diagonally below the icon away from the arc: upper half left-of-icon,
  lower half right-of-icon via the ``tip-r`` class that ``arcLay()`` toggles from the ring angle (``a >= 0``);
- <=900px the arc becomes a vertical column, so every label is pinned to the left of its icon (inside the viewport);
- the dense inline rule in ko only changes size/display and no longer fights the shared offsets.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
STYLE = SITE / "assets" / "style.css"

RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}")
TOOLTIP_SELECTOR_RE = re.compile(r"\.fz-ac(\s*\.tip-r)?\s+small")


def _tooltip_rules(css: str):
    """Every declaration block whose selector targets the arc tooltip (``.fz-ac small`` / ``.fz-ac.tip-r small``)."""
    out = []
    for sel, body in RULE_RE.findall(css):
        sel = sel.strip()
        # skip the rule wrapper text of @media by only taking selectors that end with a simple selector list
        if TOOLTIP_SELECTOR_RE.search(sel):
            decls = {}
            for part in body.split(";"):
                if ":" in part:
                    k, v = part.split(":", 1)
                    decls[k.strip().lower()] = v.strip().replace("!important", "").replace("!IMPORTANT", "")
            out.append((sel, decls))
    return out


def _styles():
    return {"style.css": STYLE.read_text(encoding="utf-8"),
            "ko": (SITE / "ko" / "studio-3d.html").read_text(encoding="utf-8"),
            "en": (SITE / "en" / "studio-3d.html").read_text(encoding="utf-8")}


def test_no_tooltip_rule_is_over_constrained_by_left_and_right_together():
    """A tooltip box may pin itself by right OR left, never by a fixed left and right at once (that collapsed the box)."""
    for name, css in _styles().items():
        for sel, d in _tooltip_rules(css):
            left, right = d.get("left"), d.get("right")
            if left is not None and right is not None:
                assert "auto" in (left, right), f"{name}: {sel} sets left:{left} and right:{right} together"


def test_shared_tooltip_is_single_line_max_content_at_auto_height():
    css = STYLE.read_text(encoding="utf-8")
    base = [d for sel, d in _tooltip_rules(css) if sel.strip() == ".fz-ac small" and d.get("position") == "absolute"]
    assert base, "the shared .fz-ac small base rule is missing"
    d = base[0]
    assert d.get("width") == "max-content", d
    assert d.get("height") == "auto", d
    assert d.get("white-space") == "nowrap", d
    assert d.get("display") == "inline-block", d
    assert d.get("position") == "absolute", d
    assert d.get("left") == "auto", d
    assert "left:54px" not in css, "the old left:54px tooltip offset must be gone"


def test_tooltip_flips_sides_by_ring_half_and_narrows_to_the_left_column():
    css = STYLE.read_text(encoding="utf-8")
    assert ".fz-ac.tip-r small{right:auto;left:calc(100% + 8px)}" in css
    # <=900px the ring is a right-hand vertical column: every label sits left of its icon inside the viewport
    media = re.search(r"@media\(max-width:900px\)\{\.fz-ac small,\.fz-ac\.tip-r small\{([^}]*)\}\}", css)
    assert media, "the <=900px tooltip rule must cover both .fz-ac small and .fz-ac.tip-r small"
    body = media.group(1)
    assert "left:auto" in body and "right:calc(100% + 8px)" in body
    assert "top:50%" in body and "transform:translateY(-50%)" in body


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_arclay_marks_the_lower_half_buttons_tip_r(lang):
    html = (SITE / lang / "studio-3d.html").read_text(encoding="utf-8")
    assert "b.classList.toggle('tip-r',a>=0)" in html
    # it is set from the same angle attribute that positions the button
    lay = html[html.index("function arcLay()"):]
    assert lay.index("b.classList.toggle('tip-r'") < lay.index("}arcLay();")


def test_ko_dense_ring_rule_keeps_the_shared_offsets_and_resets_left():
    html = (SITE / "ko" / "studio-3d.html").read_text(encoding="utf-8")
    assert "right:calc(100% + 6px)" not in html, "the old dense right offset conflicted with the shared left:54px"
    dense = html[html.index("/*fz-arc-dense*/"):html.index("#stage3 .fz-dials")]
    assert ".fz-ac small{display:none;left:auto;right:calc(100% + 8px);top:calc(100% + 4px)" in dense
    assert "width:max-content;height:auto;white-space:nowrap" in dense
    assert ".fz-ac.tip-r small{right:auto;left:calc(100% + 8px)}" in dense
    assert "@media(max-width:900px){.fz-ac small,.fz-ac.tip-r small{left:auto;right:calc(100% + 8px);top:50%;transform:translateY(-50%)}}" in dense
    for sel, d in _tooltip_rules(dense):
        left, right = d.get("left"), d.get("right")
        if left is not None and right is not None:
            assert "auto" in (left, right), f"dense rule {sel} over-constrains left/right"


def test_arc_tooltip_classes_are_only_used_by_the_3d_studio():
    """tryon-studio and the other workrooms use .pk-rail/.pk-slot; only studio-3d renders .fz-arc/.fz-ac."""
    users = sorted(p.relative_to(SITE).as_posix() for p in SITE.rglob("*.html") if "fz-ac" in p.read_text(encoding="utf-8"))
    assert users == ["en/studio-3d.html", "ko/studio-3d.html"], users
    for other in ("ko/tryon-studio.html", "en/tryon-studio.html"):
        assert "fz-ac" not in (SITE / other).read_text(encoding="utf-8")
