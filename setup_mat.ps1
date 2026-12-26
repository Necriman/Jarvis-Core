# Optional Mat-TTS v1 from matreek, CC BY-NC-SA 4.0 (noncommercial use).
$ErrorActionPreference = 'Stop'
$dest = Join-Path $PSScriptRoot "models\mat-tts-v1"
$baseUrl = "https://huggingface.co/matreek/mat-tts-v1/resolve/6bfc8ae1ae29789fd635fb31f4409809029a398a/onnx"
$files = @{
    'encoder_int8.onnx' = '4E569FCE62A72F4D46EB02380DC772D2AD20994B1937A8A5B1523BC872F1EBF5'
    'flow_int8.onnx' = 'DEE2B4A5602F406175774F6513983967B7A96917F5DC980788FB3B91636AB765'
    'stress.tsv' = '54656D88491AA1016910505AAFF9A3F8B9F4BC3EAB4D5DDA6E3D260B4D7E23AF'
    'vocos.onnx' = '879B90F2E521656F0ED64CF53ADA757F19C7164AD420BB527F650E5D3CBBDDC6'
    'voice.json' = '1B58A21C579B7BB4F9E7F07ABC8C503D0F8F4C453FD22490213AA15EA90D3851'
}
New-Item -ItemType Directory -Path $dest -Force | Out-Null
foreach ($name in $files.Keys) {
    $target = Join-Path $dest $name
    if ((Test-Path -LiteralPath $target) -and (Get-FileHash -LiteralPath $target).Hash -eq $files[$name]) { continue }
    $partial = "$target.partial"
    curl.exe --fail --location --retry 3 --output $partial "$baseUrl/$name"
    if ($LASTEXITCODE -ne 0) { throw "Failed to download $name" }
    if ((Get-FileHash -LiteralPath $partial).Hash -ne $files[$name]) { throw "SHA256 mismatch for $name" }
    Move-Item -LiteralPath $partial -Destination $target -Force
}
Write-Host "Mat-TTS v1 is ready."
