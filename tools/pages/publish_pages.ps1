# Publishes the committed site/ folder (HEAD of the current branch) to GitHub Pages: branch gh-pages of the repo, served at https://<user>.github.io/<repo>/
$log = "C:\dev\pages_publish.log"; "start $(Get-Date -Format HH:mm:ss)" | Out-File $log -Encoding utf8
function L($m) { $m | Add-Content $log; Write-Host $m }
$ErrorActionPreference = "Continue"
try {
  $repoDir = "C:\dev\ai_studio_wt\local_vton"; Set-Location $repoDir
  $remote = (git remote get-url origin).Trim(); $slug = ($remote -replace '^https://github.com/', '' -replace '\.git$', '')
  L "repo: $slug   HEAD: $(git rev-parse --short HEAD)"
  $tmp = "C:\dev\pages_build"; if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }; New-Item -ItemType Directory -Path $tmp | Out-Null
  $zip = "C:\dev\pages_site.zip"; if (Test-Path $zip) { Remove-Item $zip -Force }
  git archive --format=zip -o $zip HEAD site; if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
  tar -xf $zip -C $tmp; if ($LASTEXITCODE -ne 0) { throw "tar could not unpack the archive" }
  $out = Join-Path $tmp "site"; if (-not (Test-Path (Join-Path $out "index.html"))) { throw "site/ was not extracted" }
  $r = python (Join-Path $repoDir "tools\pages\build_pages.py") $out 2>&1 | Out-String; L "build: $r"; if ($LASTEXITCODE -ne 0) { throw "build_pages.py failed" }
  "" | Out-File (Join-Path $out ".nojekyll") -Encoding ascii
  if (Test-Path (Join-Path $out "vercel.json")) { Remove-Item (Join-Path $out "vercel.json") }
  $cnt = (Get-ChildItem $out -Recurse -File | Measure-Object).Count; $mb = "{0:N1}" -f ((Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum / 1MB); L "files: $cnt   MB: $mb"
  Set-Location $out
  git init -q -b gh-pages 2>&1 | Out-Null
  git config user.name ((git -C $repoDir config user.name)); git config user.email ((git -C $repoDir config user.email))
  git add -A 2>&1 | Out-Null; git commit -q -m "publish site from $(git -C $repoDir rev-parse --short HEAD)" 2>&1 | Out-Null
  git remote add origin $remote
  $p = git push -f origin gh-pages 2>&1 | Out-String; L "push: $p"
  $ls = git ls-remote --heads origin gh-pages; L "remote gh-pages: $ls"
  for ($i = 0; $i -lt 40; $i++) { Start-Sleep 6; $o = gh api "repos/$slug/pages/builds/latest" 2>$null | Out-String; if ($o.Trim()) { $b = $o | ConvertFrom-Json; L "pages build: $($b.status) (updated $($b.updated_at))"; if ($b.status -eq 'built' -and ((Get-Date).ToUniversalTime() - [datetime]$b.updated_at).TotalSeconds -lt 150) { break }; if ($b.status -eq 'errored') { L "build error: $($b.error.message)"; break } } }
  $info = gh api "repos/$slug/pages" | ConvertFrom-Json; L "URL: $($info.html_url)   status: $($info.status)"
} catch { L "ERROR: $($_.Exception.Message)" }
"done $(Get-Date -Format HH:mm:ss)" | Add-Content $log
