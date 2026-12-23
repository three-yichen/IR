param(
  [switch]$CoreOnly,
  [switch]$InitOrderFlow,
  [string]$RuntimeDir = $(if ($env:CODEIR_RUNTIME_DIR) { $env:CODEIR_RUNTIME_DIR } else { Join-Path $HOME '.codeir\runtime' }),
  [string]$ExampleDir = $(Join-Path $HOME 'CodeIR-Projects\OrderFlow-Demo')
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$bootstrap = Join-Path $backend 'codeir\bootstrap.py'

$python = $null
foreach ($candidate in @('python', 'python3')) {
  $command = Get-Command $candidate -ErrorAction SilentlyContinue
  if (-not $command) { continue }
  & $command.Source -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)' 2>$null
  if ($LASTEXITCODE -eq 0) { $python = $command.Source; break }
}
if (-not $python) {
  throw 'Python 3.11 or newer was not found on PATH. Install Python 3.11+ and run this script again.'
}

$arguments = @($bootstrap, '--install', '--backend-dir', $backend, '--runtime-dir', $RuntimeDir)
if ($CoreOnly) { $arguments += '--core-only' }
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw 'CodeIR dependency installation failed.' }

if ($InitOrderFlow) {
  & (Join-Path $PSScriptRoot 'init-orderflow.ps1') -Target $ExampleDir
  if ($LASTEXITCODE -ne 0) { throw 'OrderFlow example initialization failed.' }
}

Write-Host "CodeIR runtime is ready: $RuntimeDir"
Write-Host "Start the backend with: $PSScriptRoot\start-codeir.ps1"
