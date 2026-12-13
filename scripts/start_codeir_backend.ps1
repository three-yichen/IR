param(
  [int]$Port = 8765,
  [string]$PythonPath = $env:CODEIR_PYTHON,
  [string]$CodexPath = $env:CODEIR_CODEX,
  [string]$CodexModel = $env:CODEIR_CODEX_MODEL,
  [string]$DenseModel = $env:CODEIR_DENSE_MODEL,
  [string]$DataDir = $env:CODEIR_DATA_DIR
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$wslRepoRoot = (& wsl.exe -e wslpath -a $repoRoot).Trim()
if (-not $PythonPath) { $PythonPath = "python3" }

function Quote-Bash([string]$Value) {
  $single = [string][char]39
  $double = [string][char]34
  $replacement = $single + $double + $single + $double + $single
  return $single + $Value.Replace($single, $replacement) + $single
}

$exports = @()
if ($CodexPath) { $exports += "CODEIR_CODEX=$(Quote-Bash $CodexPath)" }
if ($CodexModel) { $exports += "CODEIR_CODEX_MODEL=$(Quote-Bash $CodexModel)" }
if ($DenseModel) { $exports += "CODEIR_DENSE_MODEL=$(Quote-Bash $DenseModel)" }
if ($DataDir) { $exports += "CODEIR_DATA_DIR=$(Quote-Bash $DataDir)" }
$envPrefix = if ($exports.Count) { ($exports -join "; ") + "; " } else { "" }
$command = "${envPrefix}cd $(Quote-Bash $wslRepoRoot) && $(Quote-Bash $PythonPath) -m codeir.server --host 127.0.0.1 --port $Port"

Write-Host "Starting CodeIR backend in WSL on 127.0.0.1:$Port"
Write-Host "Python: $PythonPath"
& wsl.exe -- bash -lc $command
exit $LASTEXITCODE
