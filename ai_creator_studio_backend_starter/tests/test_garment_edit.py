"""Request H: colour / fabric / pattern edits of a garment picture (app/garment_edit.py), on a synthetic tee with folds on a plain background."""
import pytest
from PIL import Image, ImageDraw, ImageStat

from app import garment_edit
from app.garment_edit import GarmentEditError, apply

W, H = 300, 400
BG = (245, 245, 245)


def tee(colour=(200, 60, 60)) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    shape = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shape).polygon([(60, 60), (110, 40), (190, 40), (240, 60), (280, 130), (240, 150), (220, 130), (220, 360), (80, 360), (80, 130), (60, 150), (20, 130)], fill=255)
    body = Image.new("RGB", (W, H), colour)
    shade = Image.linear_gradient("L").rotate(90).resize((W, H)).point(lambda v: 150 + v // 4)       # a light fall-off left to right = the folds
    body = Image.merge("RGB", [ch.point(lambda v: v) for ch in body.split()])
    body = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), body, shade.point(lambda v: 255 - v))
    img.paste(body, mask=shape)
    return img


def mean(img, box):
    return ImageStat.Stat(img.crop(box)).mean


def test_colour_changes_the_garment_and_not_the_background_and_keeps_the_shading():
    out = apply(tee(), "color", 0x2255AA)
    r, g, b = mean(out, (110, 200, 190, 320))
    assert b > r + 40, "blue now"
    assert mean(out, (0, 0, 15, 15)) == mean(tee(), (0, 0, 15, 15)), "background untouched"
    left, right = mean(out, (90, 200, 120, 320))[2], mean(out, (180, 200, 210, 320))[2]
    assert left != right, "the shading across the garment survives"


def test_every_fabric_adds_texture_inside_only():
    plain = tee()
    for name in garment_edit.FABRICS:
        out = apply(plain, "fabric", name)
        assert mean(out, (0, 0, 15, 15)) == mean(plain, (0, 0, 15, 15)), name
        inside = out.crop((100, 180, 200, 330)).convert("L")
        before = plain.crop((100, 180, 200, 330)).convert("L")
        assert inside.tobytes() != before.tobytes(), f"{name} changed nothing"
    assert apply(plain, "fabric", "denim").tobytes() != apply(plain, "fabric", "knit").tobytes(), "fabrics differ"


def test_patterns_put_a_second_colour_on_the_garment():
    for name in garment_edit.PATTERNS:
        out = apply(tee(), "pattern", {"name": name, "colour": 0xFFFFFF, "scale": 0.08})
        crop = out.crop((95, 170, 205, 340)).convert("L")
        bright = sum(1 for v in crop.tobytes() if v > 200) / (crop.width * crop.height)
        assert 0.15 < bright < 0.85, (name, bright)
        assert mean(out, (0, 0, 15, 15)) == mean(tee(), (0, 0, 15, 15)), name


def test_a_transparent_png_uses_its_alpha_as_the_garment():
    img = tee().convert("RGBA")
    alpha = Image.new("L", (W, H), 0)
    ImageDraw.Draw(alpha).rectangle([80, 60, 220, 360], fill=255)
    img.putalpha(alpha)
    out = apply(img, "color", 0x22AA55)
    assert mean(out, (100, 200, 200, 340))[1] > mean(out, (100, 200, 200, 340))[0]


@pytest.mark.parametrize("kind,value", [("color", -1), ("color", 0x1000000), ("color", True), ("color", "red"), ("fabric", "leather"), ("pattern", {"name": "floral", "colour": 0}),
                                       ("pattern", {"name": "dot"}), ("pattern", {"name": "dot", "colour": 0, "scale": 0.9}), ("pattern", "dot"), ("print", 1)])
def test_bad_values_are_refused_with_a_code(kind, value):
    with pytest.raises(GarmentEditError) as exc:
        apply(tee(), kind, value)
    assert exc.value.code == "EDIT_VALUE_INVALID"


def test_a_picture_without_a_garment_is_refused():
    with pytest.raises(GarmentEditError) as exc:
        apply(Image.new("RGB", (W, H), BG), "color", 0xFF0000)
    assert exc.value.code == "EDIT_NO_GARMENT_MASK"
    with pytest.raises(GarmentEditError) as exc:
        apply(Image.new("RGB", (W, H), BG).point(lambda v: v), "fabric", "cotton")       # nothing differs from the background corners
    assert exc.value.code == "EDIT_NO_GARMENT_MASK"


def test_an_image_pattern_tiles_the_picture_over_the_garment_and_keeps_the_folds():
    pic = Image.new("RGB", (40, 40), (20, 160, 40))
    ImageDraw.Draw(pic).rectangle([0, 0, 19, 19], fill=(240, 220, 20))
    out = apply(tee(), "pattern", {"image": "ast_x", "scale": 0.05}, pattern_image=pic)
    inside = out.crop((95, 170, 205, 340))
    g, r = mean(out, (110, 200, 190, 320))[1], mean(out, (110, 200, 190, 320))[0]
    assert g > 100 and r > 60, "the picture's green and yellow are on the garment"
    left, right = mean(out, (90, 200, 120, 320)), mean(out, (180, 200, 210, 320))
    assert left != right, "the folds still show through"
    assert mean(out, (0, 0, 15, 15)) == mean(tee(), (0, 0, 15, 15)), "background untouched"
    assert len(set(inside.convert("L").tobytes())) > 20


def test_an_image_pattern_value_is_checked_and_needs_the_picture():
    for bad in ({"image": 5}, {"image": "x"}, {"image": "ast_x", "name": "dot"}, {"image": "ast_x", "scale": 0.9}):
        with pytest.raises(GarmentEditError) as exc:
            apply(tee(), "pattern", bad, pattern_image=Image.new("RGB", (8, 8)))
        assert exc.value.code == "EDIT_VALUE_INVALID", bad
    with pytest.raises(GarmentEditError) as exc:
        apply(tee(), "pattern", {"image": "ast_x"})
    assert exc.value.code == "EDIT_VALUE_INVALID", "the picture itself was not given"
