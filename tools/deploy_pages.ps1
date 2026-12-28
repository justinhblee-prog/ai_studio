# main 최신으로 맞춘 뒤 site/ 를 Cloudflare Pages(ai-studio-site, Production)에 올리고 파일이 일치하는지 확인한다.
# 사용: PowerShell에서  .\tools\deploy_pages.ps1   (wrangler 로그인이 되어 있어야 함: npx wrangler whoami)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$dirty = git status --porcelain -- site wrangler.jsonc
if ($dirty) { throw "site/ 에 커밋되지 않은 변경이 있어 중단합니다:`n$dirty" }
git fetch -q origin
git checkout -q main
git pull -q --ff-only origin main
$sha = git log -1 --format='%h'
Write-Host "배포할 커밋: $sha"
npx --yes wrangler@4.177.0 pages deploy site --project-name ai-studio-site --branch main
$base = 'https://ai-studio-site-853.pages.dev/assets/announcers/'
$bad = 0
foreach ($f in Get-ChildItem site\assets\announcers -Filter '*_front_loop_8s.mp4.b64') {
  $tmp = Join-Path $env:TEMP 'pages_check.b64'
  curl.exe -s -H 'Cache-Control: no-cache' -o $tmp ($base + $f.Name) | Out-Null
  if ((Get-FileHash $tmp -Algorithm MD5).Hash -ne (Get-FileHash $f.FullName -Algorithm MD5).Hash) { Write-Host "불일치: $($f.Name)"; $bad++ }
}
if ($bad -eq 0) { Write-Host "확인 완료: 배포된 영상이 저장소 파일과 일치합니다 ($sha)" } else { throw "$bad 개 파일이 일치하지 않습니다" }
