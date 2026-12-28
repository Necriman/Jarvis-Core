# Установка Jarvis Core без прав администратора. Запускается из Jarvis-Setup.exe или Install.cmd.
# Строки «STEP|процент|текст» читает окно установщика.
param([switch]$Gpu, [switch]$WithQwen, [switch]$Shortcut, [switch]$InstallPython)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location -LiteralPath $PSScriptRoot
# Чужие настройки Python не должны подменять модули и источник пакетов
foreach ($name in 'PYTHONHOME', 'PYTHONPATH', 'PIP_INDEX_URL', 'PIP_EXTRA_INDEX_URL') { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
$env:PYTHONUTF8 = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
# Медленный интернет: ждать дольше и докачивать, а не начинать заново
$env:PIP_DEFAULT_TIMEOUT = '60'
$env:PIP_RETRIES = '10'
$env:PIP_RESUME_RETRIES = '20'
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$models = Join-Path $PSScriptRoot 'models'

function Write-Step([int]$percent, [string]$text) { [Console]::Out.WriteLine("STEP|$percent|$text") }

function Invoke-Native([string]$exe, [string[]]$arguments, [string]$problem) {
    # Предупреждения в stderr — не сбой. Решает только код выхода.
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    & $exe @arguments 2>&1 | ForEach-Object { [Console]::Out.WriteLine("$_") }
    $code = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($code -ne 0) { throw "$problem (код $code)" }
}

function Install-Pip([string[]]$packages, [string]$problem) {
    foreach ($attempt in 1..4) {
        try { Invoke-Native $py (@('-m', 'pip', 'install', '--no-input', '--progress-bar', 'off') + $packages) $problem; return }
        catch {
            if ($attempt -eq 4) { throw "$problem. Проверьте интернет и запустите установку снова: скачанное сохранится" }
            [Console]::Out.WriteLine("Связь прервалась, попытка $($attempt + 1) из 4"); Start-Sleep -Seconds (5 * $attempt)
        }
    }
}

function Test-Hash([string]$file, [string]$sha) {
    (Test-Path -LiteralPath $file -PathType Leaf) -and (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -eq $sha
}

# Файл появляется под своим именем, только если контрольная сумма совпала
function Get-Checked([string]$url, [string]$file, [string]$sha) {
    if (Test-Hash $file $sha) { return }
    New-Item -ItemType Directory -Force (Split-Path -Parent $file) | Out-Null
    $part = "$file.part"
    Invoke-Native "$env:SystemRoot\System32\curl.exe" @('--fail', '--location', '--silent', '--show-error', '--retry', '5', '--retry-all-errors', '--connect-timeout', '30', '--speed-limit', '1000', '--speed-time', '60',
        '--proto', '=https', '--proto-redir', '=https', '--output', $part, $url) "Не скачался файл $(Split-Path -Leaf $file)"
    if (-not (Test-Hash $part $sha)) {
        Remove-Item -LiteralPath $part -Force
        throw "Файл $(Split-Path -Leaf $file) повреждён или подменён: контрольная сумма не совпала"
    }
    Move-Item -LiteralPath $part -Destination $file -Force
}

function Get-Model([string]$url, [string]$name, [string]$sha, [string]$check) {
    if (Test-Path -LiteralPath (Join-Path $models "$name\$check") -PathType Leaf) { return }
    $zip = Join-Path $models "$name.zip"
    Get-Checked $url $zip $sha
    Expand-Archive -LiteralPath $zip -DestinationPath $models -Force
    Remove-Item -LiteralPath $zip
}

# Без этого голоса помощник работает, поэтому сбой загрузки не отменяет установку
function Get-Optional([string]$what, [scriptblock]$action) {
    try { & $action } catch { [Console]::Out.WriteLine("Пропущено: $what. $($_.Exception.Message)") }
}

function Find-Python {
    $list = @()
    foreach ($root in 'HKCU:', 'HKLM:') {
        $key = Get-ItemProperty -Path "$root\SOFTWARE\Python\PythonCore\3.12\InstallPath" -ErrorAction SilentlyContinue
        if ($key) { $list += Join-Path $key.'(default)' 'python.exe' }
    }
    $list += "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
    foreach ($exe in $list) {
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { continue }
        $found = & $exe -I -c "import sys, venv; print(sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32)"
        if ($LASTEXITCODE -eq 0 -and $found -eq 'True') { return $exe }
    }
}

try {
    if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { throw 'Нужна 64-разрядная Windows на процессоре Intel или AMD' }

    Write-Step 5 'Проверяю Python'
    if (-not (Test-Path -LiteralPath $py)) {
        $base = Find-Python
        if (-not $base) {
            if (-not $InstallPython) { throw 'Нужен Python 3.12 x64. Отметьте его установку или запустите Install.cmd -InstallPython' }
            Write-Step 7 'Скачиваю Python 3.12'
            $setup = Join-Path $PSScriptRoot 'python-3.12.10-amd64.exe'
            Get-Checked 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' $setup '67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb'
            $sign = Get-AuthenticodeSignature -LiteralPath $setup
            if ($sign.Status -ne 'Valid' -or $sign.SignerCertificate.Subject -notlike 'CN=Python Software Foundation,*') { throw 'Подпись установщика Python не прошла проверку' }
            Write-Step 10 'Устанавливаю Python 3.12'
            $run = Start-Process -FilePath $setup -Wait -PassThru -ArgumentList '/quiet InstallAllUsers=0 PrependPath=0 AssociateFiles=0 Shortcuts=0 Include_launcher=0 Include_test=0 Include_doc=0'
            Remove-Item -LiteralPath $setup -Force
            $base = Find-Python
            if (-not $base) { throw "Python не установился (код $($run.ExitCode))" }
        }
        Write-Step 13 'Готовлю окружение'
        Invoke-Native $base @('-I', '-m', 'venv', (Join-Path $PSScriptRoot '.venv')) 'Не создалось окружение Python'
    }

    Write-Step 16 'Загружаю библиотеки. Это самый долгий шаг'
    Install-Pip @('pip==25.3') 'Не обновился установщик библиотек'
    Install-Pip @('-r', 'requirements.txt') 'Не установились библиотеки'
    Write-Step 38 'Загружаю библиотеку для голоса'
    Install-Pip @('torch==2.15.0', '--index-url', 'https://download.pytorch.org/whl/cpu') 'Не установилась библиотека голоса'
    if ($Gpu) {
        Install-Pip @('nvidia-cublas-cu12', 'nvidia-cudnn-cu12==9.*') 'Не установились библиотеки NVIDIA'
    }

    Write-Step 50 'Загружаю модель имени «Джарвис»'
    Get-Model 'https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip' 'vosk-model-small-ru-0.22' '961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4' 'am\final.mdl'

    Write-Step 54 'Загружаю голос Джарвиса'
    Get-Checked 'https://models.silero.ai/models/tts/ru/v5_ru.pt' (Join-Path $models 'silero_v5_ru.pt') '7ba04d42340fe0398042eed2e0d12d62e23096d626b1b9feff4dcb1309197ab4'
    Write-Step 60 'Загружаю дополнительные голоса'
    Get-Optional 'голос Silero 4' { Get-Checked 'https://models.silero.ai/models/tts/ru/v4_ru.pt' (Join-Path $models 'silero_v4_ru.pt') '896ab96347d5bd781ab97959d4fd6885620e5aab52405d3445626eb7c1414b00' }
    Get-Optional 'голоса Vosk' { Get-Model 'https://alphacephei.com/vosk/models/vosk-model-tts-ru-0.7-multi.zip' 'vosk-model-tts-ru-0.7-multi' '5da7414fabad4df88ed2f3b930798506fe1fad40abdf1c742f7b05802d62de38' 'model.onnx' }
    Get-Optional 'узбекская речь' { Get-Model 'https://alphacephei.com/vosk/models/vosk-model-small-uz-0.22.zip' 'vosk-model-small-uz-0.22' 'ffb77328df64f222a3fac6e368e0baff9dc1258f11b6b5ca5deaa82e5f688e6a' 'am\final.mdl' }
    Get-Optional 'фильтр голоса хозяина' { Get-Checked 'https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/f0c48c298fd835726c27956a5d617bad7115627e/voxceleb_resnet34_LM.onnx' (Join-Path $models 'voxceleb_resnet34_LM.onnx') '7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068' }

    Write-Step 72 'Собираю Jarvis.exe'
    & (Join-Path $PSScriptRoot 'desktop\build.ps1') | Out-Null
    Write-Step 74 'Проверяю, что всё запускается'
    Invoke-Native $py @('-c', 'import numpy, vosk, faster_whisper, torch, customtkinter, sounddevice, onnxruntime, tools, quick, listener') 'Библиотеки не запускаются'

    if ($WithQwen) {
        Write-Step 76 'Загружаю Qwen 3.5. Около 5 ГБ, это надолго'
        & (Join-Path $PSScriptRoot 'setup_offline.ps1')
    }

    if ($Shortcut) {
        Write-Step 97 'Создаю ярлыки'
        $shell = New-Object -ComObject WScript.Shell
        foreach ($folder in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
            $link = $shell.CreateShortcut((Join-Path $folder 'Jarvis Core.lnk'))
            $link.TargetPath = Join-Path $PSScriptRoot 'Jarvis.exe'
            $link.WorkingDirectory = $PSScriptRoot
            $link.Description = 'Голосовой помощник Jarvis Core'
            $link.Save()
        }
    }
    Write-Step 100 'Готово'
} catch {
    [Console]::Out.WriteLine("ERROR|$($_.Exception.Message)")
    exit 1
}
