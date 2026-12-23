import sys, json, time, uuid, requests

B = 'http://127.0.0.1:8188'
PROMPT = ("Virtual try-on. Image 1 is the person. Image 2 is a product photo of one garment (a top or outerwear). "
          "Replace ONLY the top garment the person is wearing in image 1 with exactly the garment shown in image 2, "
          "reproducing its neckline, sleeve length, hem length, color, fabric texture and surface pattern exactly as in image 2. "
          "Keep the person's current bottoms (pants, jeans, skirt) and everything below the waist (waistband, hips, legs, shoes) exactly unchanged and visible: "
          "the garment ends at the hem shown in image 2 - do not extend it into a dress or a long coat, and never cover, shorten or remove the person's skirt or pants. "
          "Do not add or remove any detail: if image 2 has no buttons, pockets or collar, the result must have none either. "
          "Match the studio lighting of image 1: the same light direction, color temperature and softness, with the same brightness and contrast on the fabric, "
          "soft natural contact shadows under the collar, at the shoulders, along the sleeve edges and at the hem, and natural fabric folds and draping that follow the person's pose - "
          "so the garment looks physically worn in the scene, not pasted on. "
          "Keep the person's face, hair, body shape, pose, hands, shoes and the background exactly unchanged. "
          "Photorealistic fashion e-commerce photo.")


def upload(path):
    with open(path, 'rb') as f:
        r = requests.post(B + '/upload/image', files={'image': (uuid.uuid4().hex[:8] + '.png', f, 'image/png')}, data={'overwrite': 'true'})
    return r.json()['name']


def graph(person, garment, seed=42, steps=4, megapix=1.0, prompt=PROMPT, lora=True, gmp=1.0):
    g = {
        '1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': 'qwen_image_edit_2511_fp8mixed.safetensors', 'weight_dtype': 'default'}},
        '2': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': 'qwen_2.5_vl_7b_fp8_scaled.safetensors', 'type': 'qwen_image', 'device': 'default'}},
        '3': {'class_type': 'VAELoader', 'inputs': {'vae_name': 'qwen_image_vae.safetensors'}},
        '4': {'class_type': 'LoadImage', 'inputs': {'image': person}},
        '5': {'class_type': 'LoadImage', 'inputs': {'image': garment}},
        '6': {'class_type': 'ImageScaleToTotalPixels', 'inputs': {'image': ['4', 0], 'upscale_method': 'lanczos', 'megapixels': megapix, 'resolution_steps': 16}},
        '7': {'class_type': 'ImageScaleToTotalPixels', 'inputs': {'image': ['5', 0], 'upscale_method': 'lanczos', 'megapixels': gmp, 'resolution_steps': 16}},
        '10': {'class_type': 'TextEncodeQwenImageEditPlus', 'inputs': {'clip': ['2', 0], 'prompt': prompt, 'vae': ['3', 0], 'image1': ['6', 0], 'image2': ['7', 0]}},
        '11': {'class_type': 'TextEncodeQwenImageEditPlus', 'inputs': {'clip': ['2', 0], 'prompt': '', 'vae': ['3', 0], 'image1': ['6', 0], 'image2': ['7', 0]}},
        '12': {'class_type': 'VAEEncode', 'inputs': {'pixels': ['6', 0], 'vae': ['3', 0]}},
        '13': {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': ['1', 0], 'lora_name': 'Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors', 'strength_model': 1.0}},
        '14': {'class_type': 'ModelSamplingAuraFlow', 'inputs': {'model': ['13', 0] if lora else ['1', 0], 'shift': 3.0}},
        '15': {'class_type': 'KSampler', 'inputs': {'model': ['14', 0], 'positive': ['10', 0], 'negative': ['11', 0], 'latent_image': ['12', 0],
                                                    'seed': seed, 'steps': steps, 'cfg': 1.0 if lora else 4.0, 'sampler_name': 'euler', 'scheduler': 'simple', 'denoise': 1.0}},
        '16': {'class_type': 'VAEDecode', 'inputs': {'samples': ['15', 0], 'vae': ['3', 0]}},
        '17': {'class_type': 'SaveImage', 'inputs': {'images': ['16', 0], 'filename_prefix': 'tryon'}},
    }
    return g


def run(person, garment, out, **kw):
    pn, gn = upload(person), upload(garment)
    t0 = time.time()
    r = requests.post(B + '/prompt', json={'prompt': graph(pn, gn, **kw)})
    if r.status_code != 200:
        print('REJECTED', r.status_code, r.text[:600]); return None
    pid = r.json()['prompt_id']
    while True:
        h = requests.get(f'{B}/history/{pid}').json()
        if pid in h:
            st = h[pid]['status']
            if st.get('status_str') == 'error':
                print('ERROR', json.dumps(st)[:800]); return None
            imgs = h[pid]['outputs']['17']['images'][0]
            data = requests.get(B + '/view', params=imgs).content
            open(out, 'wb').write(data)
            print('saved', out, f'{time.time()-t0:.0f}s', flush=True)
            return out
        time.sleep(3)
        if time.time() - t0 > 1500:
            print('TIMEOUT'); return None


if __name__ == '__main__':
    person, garment, out = sys.argv[1:4]
    run(person, garment, out)


