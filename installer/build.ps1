# Собирать в отдельной чистой копии репозитория. В ресурс попадают только перечисленные исходники.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$dist = Join-Path $root 'dist'
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$archive = Join-Path $dist 'payload.zip'
$files = @(
    'README.md','bot_vault.py','personal_bot.py','desktop_link.py','api.py','app.pyw','brain.py','common.py','config.py','daily.py','desktop/Jarvis.ico','desktop/Jarvis-off.ico',
    'desktop/Launcher.cs','desktop/build.ps1','desktop_commands.py','desktop_core_view.py','desktop_history.py',
    'desktop_overlay.py','desktop_session.py','desktop_theme.py','dictation.py','dictation_view.py','desktop_settings.py','halt.py','board.py','island.py','hotkeys.py','events.py','connectors.py','facts.py','hub.py','news.py','watch.py','spending.py','tidy.py','hub_html.py','hub_page.py','ical.py','outside.py','own_ai.py','scenes.py','jarvis.ico','languages.py','listener.py',
    'local_actions.py','main.py','mat_voice.py','mic.py','offline.py','pilot.py','pilot_windows.py','power.py','presence.py','quick.py',
    'requirements.txt','room_check.pyw','samsung_tv.py','screen_reader.py','setup.ps1','setup_mat.ps1',
    'setup_offline.ps1','speaker.py','speech.py','talk.py','timers.py','tools.py','tray.py','tray_orb.py','volume.py','wake.py','when.py'
)
Add-Type -AssemblyName System.IO.Compression.FileSystem
Add-Type -AssemblyName System.IO.Compression
$stream = [IO.File]::Open($archive, [IO.FileMode]::Create)
try {
    $zip = New-Object IO.Compression.ZipArchive($stream, [IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($item in $files) {
            $path = Join-Path $root $item
            if ((Get-Item -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Link in package: $item" }
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $path, $item) | Out-Null
        }
    } finally { $zip.Dispose() }
} finally { $stream.Dispose() }
$file = Join-Path $dist 'Jarvis-Setup.exe'
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /reference:System.Drawing.dll /reference:System.Windows.Forms.dll /reference:System.IO.Compression.dll "/resource:$archive,payload.zip" "/resource:$root\desktop\Jarvis.ico,Jarvis.ico" "/win32icon:$root\desktop\Jarvis.ico" "/win32manifest:$PSScriptRoot\app.manifest" "/out:$file" "$PSScriptRoot\Setup.cs" "$PSScriptRoot\Style.cs"
if ($LASTEXITCODE) { throw 'Installer compilation failed' }
(Get-FileHash -LiteralPath $file).Hash.ToLowerInvariant() + '  Jarvis-Setup.exe' | Set-Content (Join-Path $dist 'SHA256SUMS') -Encoding ascii
Get-Item -LiteralPath $file
