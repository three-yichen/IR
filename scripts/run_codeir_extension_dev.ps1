$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$extension = Join-Path $root "vscode-extension"
Push-Location $extension
try {
  if (-not (Test-Path "node_modules")) { npm install --no-audit --no-fund }
  npm run compile
} finally { Pop-Location }

$code = Get-Command code -ErrorAction SilentlyContinue
if (-not $code) {
  $candidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Microsoft VS Code\Code.exe"),
    "C:\Program Files\Microsoft VS Code\Code.exe"
  )
  $found = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $found) { throw "VS Code was not found. Open this folder and press F5 instead." }
  & $found --extensionDevelopmentPath=$extension $root
} else {
  & $code.Source --extensionDevelopmentPath=$extension $root
}
