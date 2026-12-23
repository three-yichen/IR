param(
  [int]$Port = 8765,
  [string]$HostName = '127.0.0.1',
  [string]$RuntimeDir = $(if ($env:CODEIR_RUNTIME_DIR) { $env:CODEIR_RUNTIME_DIR } else { Join-Path $HOME '.codeir\runtime' })
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$python = Join-Path $RuntimeDir 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
  throw "CodeIR runtime was not found. Run install-codeir.ps1 first or select a Linux/macOS environment for the shell installer."
}
$env:PYTHONPATH = $backend
Push-Location $backend
try {
  & $python -m codeir.server --host $HostName --port $Port
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
