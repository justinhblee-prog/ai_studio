# Opens the PC try-on engine (tools/local_vton_service.py, port 8900) to a server that is not on this PC, through Cloudflare Tunnel.
# See docs/EXTERNAL_DEPLOYMENT_GUIDE.md. Windows PowerShell (the .sh script is for Linux/macOS/WSL).
#
#   .\tools\start_local_vton_tunnel.ps1 -Python C:\dev\fashn-vton-1.5\.venv\Scripts\python.exe -WeightsDir C:\dev\fashn-vton-1.5\weights
#   .\tools\start_local_vton_tunnel.ps1 -NoEngine           # the engine is already running (same token as before)
#
# What it does, in order:
#   1. makes a random token for the engine (VTON_SERVICE_TOKEN, or a new one) and prints it — the server needs that same value;
#   2. starts the engine with 127.0.0.1 and that token (unless -NoEngine) and waits for /health;
#   3. starts a Cloudflare quick tunnel to http://127.0.0.1:8900 and prints the https address it got.
# Then, on the server (Render/Railway env): LOCAL_VTON_BASE_URL = the https address, LOCAL_VTON_TOKEN = the token.
#
# The tunnel is open to the internet: the token is what keeps strangers out, so keep it and do not also open the port in the firewall.
# A quick tunnel address changes every time this script starts.
param(
  [string]$Python = $env:VTON_PYTHON,
  [string]$WeightsDir = $(if ($env:VTON_WEIGHTS_DIR) { $env:VTON_WEIGHTS_DIR } else { '.\weights' }),
  [int]$Port = 8900,
  [switch]$NoEngine
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Python) { $Python = 'python' }
$host_ = "http://127.0.0.1:$Port"

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
  Write-Host 'cloudflared is not installed. Install it first:' -ForegroundColor Red
  Write-Host '  https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/'
  Write-Host '  winget install --id Cloudflare.cloudflared     (or: scoop install cloudflared)'
  exit 1
}

$token = $env:VTON_SERVICE_TOKEN
if (-not $token) { $token = -join ((1..48) | ForEach-Object { '0123456789abcdef'[(Get-Random -Maximum 16)] }) }
$env:VTON_SERVICE_TOKEN = $token
Write-Host "engine token (put this into the server's LOCAL_VTON_TOKEN): $token" -ForegroundColor Cyan

$engine = $null
if (-not $NoEngine) {
  $log = Join-Path $env:TEMP 'local_vton_service.log'
  Write-Host "starting the engine: $Python $here\local_vton_service.py --host 127.0.0.1 --port $Port --weights-dir $WeightsDir"
  $engine = Start-Process -FilePath $Python -PassThru -NoNewWindow -RedirectStandardOutput $log -RedirectStandardError "$log.err" `
    -ArgumentList @("$here\local_vton_service.py", '--host', '127.0.0.1', '--port', "$Port", '--weights-dir', $WeightsDir)
  $up = $false
  for ($i = 0; $i -lt 90; $i++) {
    try { Invoke-RestMethod -Uri "$host_/health" -TimeoutSec 2 | Out-Null; $up = $true; break } catch { }
    if ($engine.HasExited) { Write-Host "the engine stopped. See $log and $log.err" -ForegroundColor Red; exit 1 }
    Start-Sleep -Seconds 2
  }
  if (-not $up) { Write-Host 'the engine did not answer /health in 180 s (first start with weights can be slow).' -ForegroundColor Red }
  else { Write-Host "engine is up on $host_" }
} else {
  Write-Host "not starting the engine (-NoEngine): expecting it on $host_ with this token"
}

Write-Host ''
Write-Host 'starting the tunnel. Keep this window open while you use the site.' -ForegroundColor Yellow
try {
  # --url starts a quick tunnel; the address appears on its first lines.
  & cloudflared tunnel --url $host_ 2>&1 | ForEach-Object {
    if ($_ -match 'https://([a-z0-9-]+)\.trycloudflare\.com') {
      if (-not $script:shown) {
        $script:shown = $true
        Write-Host ''
        Write-Host "  tunnel address: $($Matches[0])" -ForegroundColor Green
        Write-Host '  on the server (Render/Railway env):'
        Write-Host "    LOCAL_VTON_BASE_URL=$($Matches[0])"
        Write-Host "    LOCAL_VTON_TOKEN=$token"
      }
    }
    Write-Host $_
  }
} finally {
  if ($engine -and -not $engine.HasExited) { Stop-Process -Id $engine.Id -Force }
}
