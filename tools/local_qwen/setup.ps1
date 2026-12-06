$ErrorActionPreference='Continue'
$env:PYTHONIOENCODING='utf-8'
$root='C:\dev\ais_local\comfy'
Set-Location $root
if(-not (Test-Path "$root\ComfyUI")){ git clone --depth 1 https://github.com/comfyanonymous/ComfyUI "$root\ComfyUI" 2>&1 | Select -Last 2 }
$base = (Get-Content C:\dev\ais_local\trellis2\venv\pyvenv.cfg | Select-String '^home').ToString().Split('=')[1].Trim()
"base python dir: $base"
if(-not (Test-Path "$root\venv")){ & "$base\python.exe" -m venv "$root\venv" }
$py="$root\venv\Scripts\python.exe"
& $py -m pip install --upgrade pip 2>&1 | Select -Last 1
& $py -m pip install torch==2.8.0 torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128 2>&1 | Select -Last 2
& $py -m pip install -r "$root\ComfyUI\requirements.txt" huggingface_hub 2>&1 | Select -Last 2
git clone --depth 1 https://github.com/city96/ComfyUI-GGUF "$root\ComfyUI\custom_nodes\ComfyUI-GGUF" 2>&1 | Select -Last 1
"== torch check"; & $py -c "import torch;print(torch.__version__, torch.cuda.is_available())"
"== SETUP_DONE"
