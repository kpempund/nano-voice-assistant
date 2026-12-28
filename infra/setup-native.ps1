# Installs what Nano needs to run without Docker. Safe to run again: it skips what is there.
#   -DataHome    the folder that has .env, secrets\ and data\ (default: this checkout)
#   -LocalVoice  also installs the Wayu voice: 5.5 GB, needs an NVIDIA GPU, non-commercial use only
param([string]$DataHome = (Resolve-Path "$PSScriptRoot/..").Path, [switch]$LocalVoice)
$ErrorActionPreference = "Stop"
$DataHome = (Resolve-Path $DataHome).Path
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = "SilentlyContinue" # its progress bar makes downloads many times slower

$code = (Resolve-Path "$PSScriptRoot/..").Path
$livekitVersion = "1.13.11"
$livekitZip = "livekit_${livekitVersion}_windows_amd64.zip"
$livekitHash = "5D071EA43339F0140D24A66F0B2FF8A7BF6C4D0DCEB19B30ABCA835670213667" # from its checksums.txt

function Invoke-Tool([string]$what, [scriptblock]$command) {
    Write-Output $what
    & $command
    if ($LASTEXITCODE -ne 0) { throw "$what failed (see above)." }
}

function Install-LiveKit {
    $bin = Join-Path $DataHome "data/bin"
    $exe = Join-Path $bin "livekit-server.exe"
    if ((Test-Path $exe) -and ((& $exe --version) -match [regex]::Escape($livekitVersion))) {
        Write-Output "LiveKit $livekitVersion is there already."
        return
    }
    $work = Join-Path $bin ".download"
    if (Test-Path $work) { Remove-Item -Recurse -Force $work }
    New-Item -ItemType Directory -Force $work | Out-Null
    try {
        $zip = Join-Path $work $livekitZip
        Invoke-WebRequest -UseBasicParsing "https://github.com/livekit/livekit/releases/download/v$livekitVersion/$livekitZip" -OutFile $zip
        if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $livekitHash) { throw "$livekitZip is not the file we expect." }
        Expand-Archive $zip (Join-Path $work "files")
        Move-Item -Force (Join-Path $work "files/livekit-server.exe") $exe
        Write-Output "LiveKit $livekitVersion is ready."
    } finally {
        Remove-Item -Recurse -Force $work
    }
}

foreach ($tool in "uv", "cargo") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "$tool is not installed." }
}

Install-LiveKit
foreach ($project in "agent", "api", "services/workspace-mcp", "services/pc-control") {
    Invoke-Tool "Python packages for $project" { uv sync --quiet --frozen --no-dev --inexact --project (Join-Path $code $project) }
}
Invoke-Tool "Speech recognition" { cargo build --quiet --release --locked --manifest-path (Join-Path $code "services/asr-rs/Cargo.toml") }
& (Join-Path $code "services/asr-rs/export-model.ps1") -DataHome $DataHome

if ($LocalVoice) {
    $wayu = Join-Path $code "services/wayu-tts"
    Invoke-Tool "Python packages for services/wayu-tts" { uv sync --quiet --frozen --no-dev --inexact --project $wayu }
    $env:HF_HOME = Join-Path $DataHome "data/models/.hf"
    $env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
    # The same revision as in serve.py.
    Invoke-Tool "The Wayu voice" { & "$wayu/.venv/Scripts/hf.exe" download wayu-ai/wayu-paxa-tts-edge --revision 8196688df56a8d08ccfa186505343adff412ab6b --quiet }
}

if (-not (Get-ChildItem (Join-Path $DataHome "data/google/credentials/*.json") -ErrorAction SilentlyContinue)) {
    Write-Output "Google: connect it on the Connections page, or bring the login over from Docker with infra\import-google-login.ps1."
}
Write-Output "Done."
