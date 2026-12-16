import os, requests, shutil, sys, time
base = r'C:\dev\ais_local\comfy\ComfyUI\models'
items = [
 ('https://huggingface.co/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors', base + r'\loras\Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors'),
 ('https://huggingface.co/Comfy-Org/Qwen-Image-Edit_ComfyUI/resolve/main/split_files/diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors', base + r'\diffusion_models\qwen_image_edit_2511_fp8mixed.safetensors'),
]
print('free GB', shutil.disk_usage('C:\\').free / 1e9, flush=True)
for url, dst in items:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    have = os.path.getsize(dst) if os.path.exists(dst) else 0
    h = requests.head(url, allow_redirects=True, timeout=60); total = int(h.headers.get('content-length', 0))
    if total and have == total: print('skip', dst, flush=True); continue
    hdr = {'Range': f'bytes={have}-'} if have else {}
    r = requests.get(url, headers=hdr, stream=True, timeout=60)
    mode = 'ab' if have and r.status_code == 206 else 'wb'
    t = time.time(); n = 0
    with open(dst, mode) as f:
        for ch in r.iter_content(8 << 20):
            f.write(ch); n += len(ch)
            if time.time() - t > 30: print(os.path.basename(dst), round((have + n) / 1e9, 2), '/', round(total / 1e9, 2), flush=True); t = time.time()
    print('done', dst, os.path.getsize(dst), flush=True)
print('ALL DONE', flush=True)
