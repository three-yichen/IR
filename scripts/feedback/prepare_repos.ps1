$ErrorActionPreference = "Stop"
$root = "F:\IR\IR"
$runs = "$root\.scratch\fb_runs"
$tardir = "F:\IR\IR\.scratch\tarballs"
$sel  = Get-Content "$root\results\feedback\selection.json" -Raw | ConvertFrom-Json
$git  = "D:\Git\cmd\git.exe"
foreach ($t in $sel.selected) {
  $qid = $t.qid
  $target = Join-Path $runs $qid
  $repo = Join-Path $target "repo"
  if (Test-Path (Join-Path $repo ".git")) { Write-Output "$qid exists"; continue }
  $tb = Join-Path $tardir "$qid.tar.gz"
  if (-not (Test-Path $tb)) { Write-Output "$qid missing tarball"; continue }
  New-Item -ItemType Directory -Force $target | Out-Null
  $staging = Join-Path $target "_extract"
  if (Test-Path $staging) { Remove-Item -Recurse -Force $staging }
  New-Item -ItemType Directory -Force $staging | Out-Null
  & "C:\Windows\system32\tar.exe" -xzf $tb -C $staging
  $dirs = Get-ChildItem -Path $staging -Directory
  if ($dirs.Count -ne 1) { throw "unexpected layout for $qid" }
  if (Test-Path $repo) { Remove-Item -Recurse -Force $repo }
  Move-Item -LiteralPath $dirs[0].FullName -Destination $repo
  Remove-Item -Recurse -Force $staging
  Push-Location $repo
  & $git init -q
  & $git add -A
  $env:GIT_AUTHOR_NAME="feedback-experiment"; $env:GIT_AUTHOR_EMAIL="fb@example.invalid"
  $env:GIT_COMMITTER_NAME="feedback-experiment"; $env:GIT_COMMITTER_EMAIL="fb@example.invalid"
  & $git commit -q -m "base commit $($t.base_commit)" --no-gpg-sign
  $head = (& $git rev-parse HEAD).Trim()
  Pop-Location
  $n = (Get-ChildItem -Path $repo -Recurse -File | Where-Object { $_.FullName -notmatch "\\\.git\\" }).Count
  $sha = (Get-FileHash $tb -Algorithm SHA256).Hash.ToLower()
  Set-Content -Path (Join-Path $target "tarball.sha256") -Value $sha
  Write-Output "$qid ready baseline=$($head.Substring(0,8)) files=$n sha256=$($sha.Substring(0,16))"
}

