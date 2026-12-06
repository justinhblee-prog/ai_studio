p = r'C:\dev\ais_local\comfy\render_proj.py'
s = open(p, encoding='utf-8-sig').read()
s = s.replace("PT = torch.tensor(pa, device=dev)[None]",
              "PT = torch.tensor(pa, device=dev)[None]\nMK = torch.tensor(np.asarray(Image.open(photo[:-4] + '_mask.png').convert('L')).astype(np.float32)[..., None] / 255, device=dev)[None]")
s = s.replace("    w = ((nz - 0.35) / 0.4).clamp(0, 1)\n",
              "    w = ((nz - 0.35) / 0.4).clamp(0, 1)\n    w = w * dr.texture(MK, pu.clamp(0, 1), filter_mode='linear')\n")
open(p, 'w', encoding='utf-8').write(s)
print('patched')
