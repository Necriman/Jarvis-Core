# Дополнение к setup.ps1. Локальная установка без админских прав и фоновой службы Windows.
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { throw "Сначала запустите Install.cmd" }
$dest = Join-Path $PSScriptRoot "models\ollama"
$archive = Join-Path $PSScriptRoot "models\ollama-windows-amd64.zip"
if (-not (Test-Path -LiteralPath (Join-Path $dest "ollama.exe"))) {
    New-Item -ItemType Directory -Path $dest -Force | Out-Null
    $url = "https://github.com/ollama/ollama/releases/download/v0.40.24/ollama-windows-amd64.zip"
    $hash = "facd06d85ff7375a14e8f32a0b32295357a8325500090b7768ab3d3b05dbda7d"
    if (-not (Test-Path -LiteralPath $archive) -or (Get-FileHash -LiteralPath $archive).Hash -ne $hash) {
        # Файл большой: после обрыва, и даже после перезапуска установки, докачивается остаток
        $part = "$archive.part"
        foreach ($attempt in 1..6) {
            if ((Test-Path -LiteralPath $part) -and (Get-FileHash -LiteralPath $part).Hash -eq $hash) { break }
            & "$env:SystemRoot\System32\curl.exe" --fail --location --silent --show-error --connect-timeout 30 --speed-limit 1000 --speed-time 60 `
                --proto "=https" --proto-redir "=https" --continue-at - --output $part $url
            if ($LASTEXITCODE -eq 0) { break }
            if ($attempt -eq 6) { throw "Не скачалась Ollama. Проверьте интернет и запустите установку снова: загрузка продолжится" }
            Start-Sleep -Seconds (5 * $attempt)
        }
        if ((Get-FileHash -LiteralPath $part).Hash -ne $hash) {
            Remove-Item -LiteralPath $part
            throw "Файл Ollama повреждён или подменён: контрольная сумма не совпала. Запустите установку снова"
        }
        Move-Item -LiteralPath $part -Destination $archive -Force
    }
    & "$env:SystemRoot\System32\tar.exe" -xf $archive -C $dest
    if ($LASTEXITCODE -ne 0) { throw "Не распаковалась Ollama. Проверьте свободное место" }
    Remove-Item -LiteralPath $archive
}
& $python .\offline.py --pull
if ($LASTEXITCODE -ne 0) { throw "Не скачалась модель Qwen. Проверьте интернет и свободное место" }
