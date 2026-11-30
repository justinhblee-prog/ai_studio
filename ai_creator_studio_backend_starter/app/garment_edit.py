"""Request H (answer): change a garment PICTURE's colour, fabric or pattern before it goes to a try-on, with Pillow only (no model, no network, no paid call).

``apply(img, kind, value)`` -> a new picture: the garment area is found against the plain background (or the PNG's alpha), the edit is made inside that area only, the garment's own
shading (folds, shadows) is kept. Not wired into the try-on job yet: the contract (``edit: {kind, value}``) waits for the design window.

kind="color"   value = 0xRRGGBB
kind="fabric"  value = one of FABRICS (same names as the 3D engine)
kind="pattern" value = {"name": "stripe"|"check"|"dot", "colour": 0xRRGGBB (second colour), "scale": 0.02..0.2 (period as a share of the garment width, default 0.06)}
               or {"image": <an image asset id>, "scale": ...}: that picture tiled over the garment (the caller makes sure the picture may be used: rights confirmed, no person); ``apply`` then needs ``pattern_image=``
shortcut: the garment area is "not like the background corners", so a garment with a plain light background works and a busy photo does not (it raises EDIT_NO_GARMENT_MASK): upgrade with a real segmentation model.
"""
from __future__ import annotations

import random
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

FABRICS = ("cotton", "linen", "denim", "knit", "silk")
PATTERNS = ("stripe", "check", "dot")
MIN_SHARE, MAX_SHARE = 0.03, 0.97          # the garment must cover this share of the picture, else there is nothing (or everything) to edit


class GarmentEditError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _mask(img: Image.Image) -> Image.Image:
    """255 inside the garment, 0 outside, soft edge."""
    if "A" in img.getbands() and ImageStat.Stat(img.getchannel("A")).extrema[0][0] < 250:
        m = img.getchannel("A").point(lambda v: 255 if v > 127 else 0)
    else:
        rgb = img.convert("RGB")
        w, h = rgb.size
        corners = [rgb.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
        bg = tuple(sorted(c[i] for c in corners)[1] for i in range(3))             # median of the four corners
        diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg))
        m = ImageChops.lighter(ImageChops.lighter(diff.getchannel("R"), diff.getchannel("G")), diff.getchannel("B")).point(lambda v: 255 if v > 24 else 0)
        m = m.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))      # close small gaps in the cloth
    share = ImageStat.Stat(m).mean[0] / 255
    if not MIN_SHARE <= share <= MAX_SHARE:
        raise GarmentEditError("EDIT_NO_GARMENT_MASK", f"no garment area found (covers {share:.0%} of the picture)")
    return m.filter(ImageFilter.GaussianBlur(1.2))


def _shading(rgb: Image.Image, mask: Image.Image) -> Image.Image:
    """The garment's brightness relative to its own average (1.0 = average), as an L picture scaled 0..255 around 128: folds and shadows survive the edit."""
    lum = rgb.convert("L")
    mean = max(1.0, ImageStat.Stat(lum, mask=mask.point(lambda v: 255 if v > 127 else 0)).mean[0])
    return lum.point(lambda v: max(0, min(255, round(128 * v / mean))))


def _tint(shade: Image.Image, colour: tuple[int, int, int]) -> Image.Image:
    return Image.merge("RGB", [shade.point(lambda v, c=c: min(255, round(c * v / 128))) for c in colour])


def _tile(pic: Image.Image, size: tuple[int, int], width: int) -> Image.Image:
    """The picture scaled to ``width`` px wide and repeated to cover ``size``."""
    pic = pic.convert("RGB")
    pic = pic.resize((max(2, width), max(2, round(pic.height * max(2, width) / pic.width))), Image.LANCZOS)
    out = Image.new("RGB", size)
    for y in range(0, size[1], pic.height):
        for x in range(0, size[0], pic.width):
            out.paste(pic, (x, y))
    return out


def _shade_with(colour: Image.Image, shade: Image.Image) -> Image.Image:
    """``colour`` darkened / lightened by the garment's own folds (shade 128 = unchanged)."""
    return Image.merge("RGB", [ImageChops.multiply(ch, shade).point(lambda v: min(255, v * 2)) for ch in colour.split()])


def _rgb(value: int) -> tuple[int, int, int]:
    return (value >> 16) & 255, (value >> 8) & 255, value & 255


def _texture(kind: str, size: tuple[int, int]) -> tuple[Image.Image, float]:
    """(an L picture around 128, how strongly to apply it 0..1) for a fabric."""
    w, h = size
    rnd = random.Random(7)
    img = Image.new("L", size, 128)
    d = ImageDraw.Draw(img)
    step = max(2, w // 120)                                                            # thread size follows the picture size
    if kind == "cotton":
        for x in range(0, w, step):
            d.line([(x, 0), (x, h)], fill=108)
        for y in range(0, h, step):
            d.line([(0, y), (w, y)], fill=150 if y % (2 * step) else 112)
        return img.filter(ImageFilter.GaussianBlur(0.4)), 0.9
    if kind == "linen":
        for _ in range(w * h // 700):                                               # slubs: short uneven threads
            x, y, n = rnd.randrange(w), rnd.randrange(h), rnd.randrange(6, 26)
            d.line([(x, y), (x + n, y)] if rnd.random() < 0.5 else [(x, y), (x, y + n)], fill=rnd.choice((100, 110, 150, 160)))
        return img.filter(ImageFilter.GaussianBlur(0.5)), 0.9
    if kind == "denim":
        for k in range(-h, w, step * 3):                                            # diagonal twill ribs
            d.line([(k, 0), (k + h, h)], fill=92, width=step)
        return img.filter(ImageFilter.GaussianBlur(0.4)), 0.9
    if kind == "knit":
        s = step * 3
        for y in range(0, h, s):
            for x in range(0, w, s):
                d.line([(x, y), (x + s // 2, y + s)], fill=108)
                d.line([(x + s // 2, y + s), (x + s, y)], fill=148)
        return img.filter(ImageFilter.GaussianBlur(0.6)), 0.9
    ramp = Image.linear_gradient("L").resize(size)                                  # silk: no weave, a soft long highlight
    return ramp.filter(ImageFilter.GaussianBlur(w // 6)).point(lambda v: 96 + v * 3 // 10), 0.9


def _pattern_mask(name: str, size: tuple[int, int], period: int) -> Image.Image:
    """255 where the second colour goes."""
    w, h = size
    img = Image.new("L", size, 0)
    d = ImageDraw.Draw(img)
    if name == "stripe":
        for x in range(0, w, 2 * period):
            d.rectangle([x, 0, x + period - 1, h], fill=255)
    elif name == "check":
        for y in range(0, h, period):
            for x in range(0, w, period):
                if (x // period + y // period) % 2:
                    d.rectangle([x, y, x + period - 1, y + period - 1], fill=255)
    else:
        r = max(2, period // 3)
        for row, y in enumerate(range(period // 2, h, period)):
            for x in range(period // 2 + (period // 2) * (row % 2), w, period):
                d.ellipse([x - r, y - r, x + r, y + r], fill=255)
    return img


VERSION = "garment-edit-2"


def check(kind: str, value: Any) -> None:
    """Raises GarmentEditError(EDIT_VALUE_INVALID) for a kind or value the editor cannot use (no picture needed)."""
    if kind not in ("color", "fabric", "pattern"):
        raise GarmentEditError("EDIT_VALUE_INVALID", f"unknown edit kind {kind!r}")
    if kind == "color":
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 0xFFFFFF:
            raise GarmentEditError("EDIT_VALUE_INVALID", "colour must be 0xRRGGBB")
    elif kind == "fabric":
        if value not in FABRICS:
            raise GarmentEditError("EDIT_VALUE_INVALID", f"fabric must be one of {', '.join(FABRICS)}")
    else:
        if isinstance(value, dict) and "image" in value:
            if set(value) - {"image", "scale"} or not isinstance(value["image"], str) or not value["image"].startswith("ast_") or len(value["image"]) > 80:
                raise GarmentEditError("EDIT_VALUE_INVALID", "an image pattern needs an image asset id (and optionally a scale)")
        elif not isinstance(value, dict) or value.get("name") not in PATTERNS or isinstance(value.get("colour"), bool) or not isinstance(value.get("colour"), int) or not 0 <= value["colour"] <= 0xFFFFFF:
            raise GarmentEditError("EDIT_VALUE_INVALID", "pattern needs name (stripe|check|dot) and colour (0xRRGGBB), or an image asset id")
        scale = value.get("scale", 0.06)
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not 0.02 <= scale <= 0.2:
            raise GarmentEditError("EDIT_VALUE_INVALID", "pattern scale must be 0.02 to 0.2")


def apply(img: Image.Image, kind: str, value: Any, pattern_image: Image.Image | None = None) -> Image.Image:
    """A new RGB picture with the garment edited; the background is untouched. Raises GarmentEditError."""
    check(kind, value)
    mask = _mask(img)
    rgb = img.convert("RGB")
    shade = _shading(rgb, mask)
    if kind == "color":
        new = _tint(shade, _rgb(value))
    elif kind == "fabric":
        tex, strength = _texture(value, rgb.size)
        grain = ImageChops.blend(Image.new("L", rgb.size, 128), tex, strength)                  # texture around 128
        new = Image.merge("RGB", [ImageChops.add(ch, grain, 1, -128) for ch in rgb.split()])        # + (texture - 128), clipped
    else:
        x0, y0, x1, y1 = mask.point(lambda v: 255 if v > 127 else 0).getbbox()
        period = max(3, round((x1 - x0) * value.get("scale", 0.06)))
        if "image" in value:
            if pattern_image is None:
                raise GarmentEditError("EDIT_VALUE_INVALID", "the pattern picture was not given")
            new = _shade_with(_tile(pattern_image, rgb.size, period * 4), shade)          # one picture repeat = 4 periods wide
        else:
            over = _tint(shade, _rgb(value["colour"]))
            new = Image.composite(over, rgb, _pattern_mask(value["name"], rgb.size, period).filter(ImageFilter.GaussianBlur(0.6)))
    return Image.composite(new, rgb, mask)
