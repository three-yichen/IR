param([switch]$Install)

$ErrorActionPreference = "Stop"
$extensionRoot = Join-Path (Split-Path -Parent $PSScriptRoot) "vscode-extension"
Push-Location $extensionRoot
try {
  if (-not (Test-Path "node_modules")) { npm install --no-audit --no-fund }
  npm run compile
  npm run package
  $vsix = Get-ChildItem -Filter "codeir-intelligent-code-retrieval-repair-*.vsix" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
  if (-not $vsix) { throw "VSIX package was not produced." }
  Write-Host "VSIX: $($vsix.FullName)"
  if ($Install) {
    $codeCli = Get-Command code -ErrorAction SilentlyContinue
    if (-not $codeCli) { throw "VS Code CLI 'code' is not on PATH. Install the VSIX manually." }
    & $codeCli.Source --install-extension $vsix.FullName --force
  }
} finally {
  Pop-Location
}
