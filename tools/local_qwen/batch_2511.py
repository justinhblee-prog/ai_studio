import sys, time
sys.path.insert(0, r'C:\dev\ais_local\comfy')
from run_tryon_2511 import run, PROMPT
R = r'C:\Users\justo\OneDrive\Documents\0. Project\1. AI Studio'
P = R + r'\images\library\model-01.png'
G = R + r'\gen\garments_20261122\single\\'
PC = ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of a long coat. "
      "Dress the person in image 1 in exactly this coat from image 2, worn open over her existing clothes, with the same length, color, collar, belt and fabric as in image 2. "
      "Do not add or remove any detail. Keep the person's face, hair, body shape, pose, hands, shoes and the background exactly unchanged. "
      "Photorealistic fashion e-commerce photo.")
items = [('oxford','gar_tops_01_c3',PROMPT),('knit','gar_tops_01_c5',PROMPT),('dress','gar_dresses_01_c1',PROMPT),
         ('floralwrap','gar_dresses_01_c2',PROMPT),('leather','gar_tops_02_c3',PROMPT),('trenchcoat','gar_tops_01_c8',PC),
         ('stripesun','gar_dresses_01_c7',PROMPT),('silkblouse','gar_tops_01_c4',PROMPT)]
for n,g,pr in items:
    t=time.time(); ok=run(P, G+g+'.png', rf'C:\dev\ais_local\comfy\n11_{n}.png', prompt=pr)
    print(n, ok, round(time.time()-t), 's', flush=True)
print('done', flush=True)
