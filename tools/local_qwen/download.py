import os, shutil, time
from huggingface_hub import hf_hub_download
M = r'C:\dev\ais_local\comfy\ComfyUI\models'
jobs = [
    ('Comfy-Org/Qwen-Image_ComfyUI', 'split_files/vae/qwen_image_vae.safetensors', 'vae'),
    ('lightx2v/Qwen-Image-Lightning', 'Qwen-Image-Edit-2509/Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors', 'loras'),
    ('Comfy-Org/Qwen-Image_ComfyUI', 'split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors', 'text_encoders'),
    ('Comfy-Org/Qwen-Image-Edit_ComfyUI', 'split_files/diffusion_models/qwen_image_edit_2509_fp8_e4m3fn.safetensors', 'diffusion_models'),
]
for repo, fn, sub in jobs:
    dst = os.path.join(M, sub); os.makedirs(dst, exist_ok=True)
    target = os.path.join(dst, os.path.basename(fn))
    if os.path.exists(target) and os.path.getsize(target) > 1e6:
        print('have', target, flush=True); continue
    t = time.time()
    p = hf_hub_download(repo, fn, local_dir=os.path.join(M, '_dl'))
    shutil.move(p, target)
    print('done', os.path.basename(fn), round(os.path.getsize(target) / 1e9, 2), 'GB', round(time.time() - t), 's', flush=True)
print('DOWNLOAD_DONE', flush=True)
