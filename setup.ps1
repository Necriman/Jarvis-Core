param([switch]$Gpu, [switch]$WithQwen)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$ProgressPreference = "SilentlyContinue"
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$pyw = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"

Write-Host "1/3 Виртуальное окружение Python..." -ForegroundColor Cyan
if (-not (Test-Path $py)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Install Python 3.11 x64 first" }
}
& $py -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Python package installation failed" }
& $py -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Python package installation failed" }
& $py -m pip install torch --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw "Python package installation failed" }
if ($Gpu) {
    & $py -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
    if ($LASTEXITCODE -ne 0) { throw "Python package installation failed" }
}

Write-Host "2/3 Модель для слова 'Джарвис' (Vosk, ~45 МБ)..." -ForegroundColor Cyan
$model = Join-Path $PSScriptRoot "models\vosk-model-small-ru-0.22"
if (-not (Test-Path $model)) {
    New-Item -ItemType Directory -Force (Join-Path $PSScriptRoot "models") | Out-Null
    $zip = Join-Path $PSScriptRoot "models\vosk.zip"
    Invoke-WebRequest "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip" -OutFile $zip
    Expand-Archive $zip -DestinationPath (Join-Path $PSScriptRoot "models") -Force
    Remove-Item $zip
}
$speakerModel = Join-Path $PSScriptRoot "models\voxceleb_resnet34_LM.onnx"
if (-not (Test-Path -LiteralPath $speakerModel)) {
    try {
        $speakerUrl = "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/f0c48c298fd835726c27956a5d617bad7115627e/voxceleb_resnet34_LM.onnx"
        Invoke-WebRequest -Uri $speakerUrl -OutFile "$speakerModel.part"
        if ((Get-FileHash -LiteralPath "$speakerModel.part").Hash -ne "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068") {
            throw "WeSpeaker checksum mismatch"
        }
        Move-Item -LiteralPath "$speakerModel.part" -Destination $speakerModel -Force
    } catch {
        Write-Warning "WeSpeaker unavailable. Voice profile setup will require another download."
    }
}
$voiceModel = Join-Path $PSScriptRoot "models\vosk-model-tts-ru-0.7-multi"
$voiceFiles = "model.onnx", "config.json", "dictionary"
$missingVoiceFiles = $voiceFiles | Where-Object { -not (Test-Path -LiteralPath (Join-Path $voiceModel $_) -PathType Leaf) }
if ($missingVoiceFiles) {
    Write-Host "    + офлайн-голоса Vosk — Михаил и Дмитрий (~129 МБ)..." -ForegroundColor Cyan
    $voiceZip = "$voiceModel.zip"
    Invoke-WebRequest "https://alphacephei.com/vosk/models/vosk-model-tts-ru-0.7-multi.zip" -OutFile $voiceZip
    if ((Get-FileHash -LiteralPath $voiceZip -Algorithm MD5).Hash -ne "12503d544f4c2f038257260242a8f5d1") {
        throw "Архив голосов Vosk скачан с ошибкой. Запустите setup.ps1 повторно."
    }
    Expand-Archive -LiteralPath $voiceZip -DestinationPath (Join-Path $PSScriptRoot "models") -Force
    Remove-Item -LiteralPath $voiceZip
}
$silero = Join-Path $PSScriptRoot "models\silero_v4_ru.pt"
if (-not (Test-Path $silero)) {
    Write-Host "    + офлайн-голос Silero (~60 МБ)..." -ForegroundColor Cyan
    Invoke-WebRequest "https://models.silero.ai/models/tts/ru/v4_ru.pt" -OutFile $silero
}
if ((Get-FileHash -LiteralPath $silero).Hash -ne "896ab96347d5bd781ab97959d4fd6885620e5aab52405d3445626eb7c1414b00") { throw "Silero v4 SHA256 mismatch" }
$silero5 = Join-Path $PSScriptRoot "models\silero_v5_ru.pt"
if (-not (Test-Path $silero5)) {
    Write-Host "    + голоса Silero v5 (~140 МБ)..." -ForegroundColor Cyan
    Invoke-WebRequest "https://models.silero.ai/models/tts/ru/v5_ru.pt" -OutFile $silero5
}
if ((Get-FileHash -LiteralPath $silero5).Hash -ne "7ba04d42340fe0398042eed2e0d12d62e23096d626b1b9feff4dcb1309197ab4") { throw "Silero v5 SHA256 mismatch" }
New-Item -ItemType Directory -Force (Join-Path $PSScriptRoot "models\piper") | Out-Null
foreach ($v in "dmitri", "denis", "ruslan") {
    $base = "https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/$v/medium/ru_RU-$v-medium"
    foreach ($ext in ".onnx", ".onnx.json") {
        $f = Join-Path $PSScriptRoot "models\piper\ru_RU-$v-medium$ext"
        if (-not (Test-Path $f)) { Write-Host "    + голос Piper $v$ext..." -ForegroundColor Cyan; Invoke-WebRequest "$base$ext" -OutFile $f }
    }
}


Write-Host "3/3 Создаю Jarvis.exe..." -ForegroundColor Cyan
& (Join-Path $PSScriptRoot "desktop\build.ps1")
if ($WithQwen) { & (Join-Path $PSScriptRoot "setup_offline.ps1") }
Write-Host "Готово. Теперь запустите Jarvis.exe." -ForegroundColor Green
