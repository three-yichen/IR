param([switch]$Install)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCommand) { $pythonCommand = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $pythonCommand) { throw 'Python 3.11 or newer is required to build the release package.' }

& $pythonCommand.Source (Join-Path $root 'scripts\package_codeir_release.py')
if ($LASTEXITCODE -ne 0) { throw 'CodeIR release packaging failed.' }
$vsix = Join-Path $root 'dist\release\CodeIR-v0.2.0.vsix'
if (-not (Test-Path -LiteralPath $vsix)) { throw "Expected VSIX was not produced: $vsix" }

Write-Host "VSIX: $vsix"
if ($Install) {
  $codeCli = Get-Command code -ErrorAction SilentlyContinue
  if (-not $codeCli) { throw "VS Code CLI 'code' is not on PATH. Install the VSIX manually." }
  & $codeCli.Source --install-extension $vsix --force
}
