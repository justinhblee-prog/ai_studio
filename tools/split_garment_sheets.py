"""Cut the 3 x 3 garment sheets (gen/garments_*/gar_*.png) into one picture per garment: gen/garments_*/single/gar_<kind>_<sheet>_c<1..9>.png (row by row)."""
import pathlib, sys
from PIL import Image

root = pathlib.Path(r'C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio\gen')
MARGIN = 7
for folder in sorted(root.glob('garments_*')):
    out = folder / 'single'
    out.mkdir(exist_ok=True)
    for sheet in sorted(folder.glob('gar_*.png')):
        im = Image.open(sheet).convert('RGBA')
        bg = Image.new('RGBA', im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg.convert('RGB')
        w, h = im.size
        cw, ch = w / 3, h / 3
        for r in range(3):
            for c in range(3):
                box = (int(c * cw) + MARGIN, int(r * ch) + MARGIN, int((c + 1) * cw) - MARGIN, int((r + 1) * ch) - MARGIN)
                n = r * 3 + c + 1
                name = f'{sheet.stem}_c{n}.png'
                im.crop(box).save(out / name)
        print(sheet.name, '->', 9, 'pictures', flush=True)
print('done', len(list(out.glob('*.png'))))
