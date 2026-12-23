param([string]$Target = $(Join-Path $HOME 'CodeIR-Projects\OrderFlow-Demo'))

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$bundle = Join-Path $root 'examples\orderflow-demo.bundle'
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'Git was not found on PATH.' }
if (Test-Path -LiteralPath $Target) {
  if (-not (Test-Path -LiteralPath (Join-Path $Target '.git'))) { throw "Target exists and is not a Git repository: $Target" }
  Write-Host "OrderFlow example already exists: $Target"
  exit 0
}
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Target) | Out-Null
& git clone --quiet $bundle $Target
if ($LASTEXITCODE -ne 0) { throw 'Could not clone the bundled OrderFlow repository.' }
Write-Host "OrderFlow example: $Target"
Write-Host "Customer report: $root\examples\orderflow\issue.md"
