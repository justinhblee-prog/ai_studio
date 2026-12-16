# Optional INT4 engine (Nunchaku, Apache-2.0). Setup lives in C:\dev\ais_local\nq (site\, ComfyUI\, custom_nodes\ComfyUI-nunchaku, model svdq-int4_r32-qwen-image-edit-2509-lightning-4steps-251115.safetensors).
# Then start the service with:  $env:VTON_INT4_URL='http://127.0.0.1:8189'
# NOTE: run it INSTEAD of the fp8 ComfyUI for try-on speed; two engines at once contend for the 8GB GPU (measured slower).
$env:PYTHONPATH='C:\dev\ais_local\nq\site'
Set-Location C:\dev\ais_local\nq\ComfyUI
& C:\dev\ais_local\comfy\venv\Scripts\python.exe main.py --port 8189 --listen 127.0.0.1
