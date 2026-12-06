$c = Get-NetTCPConnection -LocalPort 8901 -State Listen -ErrorAction SilentlyContinue
if($c){ Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue; Start-Sleep 4 }
$c = Get-NetTCPConnection -LocalPort 8900 -State Listen -ErrorAction SilentlyContinue
if($c){ Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue; Start-Sleep 3 }
Set-Location C:\dev\ais_local\comfy\ComfyUI
$env:PYTHONIOENCODING='utf-8'
Start-Process -WindowStyle Hidden -FilePath C:\dev\ais_local\comfy\venv\Scripts\python.exe -ArgumentList 'main.py','--listen','127.0.0.1','--port','8188','--disable-auto-launch' -RedirectStandardOutput C:\dev\ais_local\comfy\comfy_out.log -RedirectStandardError C:\dev\ais_local\comfy\comfy_err.log
for($i=0;$i -lt 60;$i++){ Start-Sleep 3; try{ $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 http://127.0.0.1:8188/object_info/TextEncodeQwenImageEditPlus; "comfy up after $($i*3)s; node present: " + ($r.Content.Length -gt 100); break }catch{} }
