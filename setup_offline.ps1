# Дополнение к setup.ps1. Локальная установка без админских прав и фоновой службы Windows.
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { throw "Run setup.ps1 first" }
$dest = Join-Path $PSScriptRoot "models\ollama"
$archive = Join-Path $PSScriptRoot "models\ollama-windows-amd64.zip"
if (-not (Test-Path -LiteralPath (Join-Path $dest "ollama.exe"))) {
    New-Item -ItemType Directory -Path $dest -Force | Out-Null
    $url = "https://github.com/ollama/ollama/releases/download/v0.40.24/ollama-windows-amd64.zip"
    $hash = "facd06d85ff7375a14e8f32a0b32295357a8325500090b7768ab3d3b05dbda7d"
    if (-not (Test-Path -LiteralPath $archive) -or (Get-FileHash -LiteralPath $archive).Hash -ne $hash) {
        curl.exe --fail --location --retry 3 --output $archive $url
        if ($LASTEXITCODE -ne 0) { throw "Ollama download failed" }
    }
    if ((Get-FileHash -LiteralPath $archive).Hash -ne $hash) { throw "Ollama SHA256 mismatch" }
    tar.exe -xf $archive -C $dest
    if ($LASTEXITCODE -ne 0) { throw "Ollama extraction failed" }
    Remove-Item -LiteralPath $archive
}
& $python .\offline.py --pull
if ($LASTEXITCODE -ne 0) { throw "Ollama model download failed" }
