# Puts the two speech models in <data home>/data/models. Safe to run again: it skips what is there.
# It needs Docker once, with the asr image and volume of infra/docker-compose.yml.
param([string]$DataHome = (Resolve-Path "$PSScriptRoot/../..").Path)
$ErrorActionPreference = "Stop"
$DataHome = (Resolve-Path $DataHome).Path # Docker needs the full path

$image = "infra-asr"
$volume = "infra_asr-models"
$revision = "3b1d21c5219dcd9a8fc72ff7c6e854a09e2d0c1b"
$tool = "https://raw.githubusercontent.com/pongib/typhoon-asr-inference/$revision/engine/tools/export_weights.py"
$toolHash = "271E801F5112FA05839900975CDD685A67B9B9615CBEB6B36CA5161DF318ADBA"
$hub = "/models/.hf/hub"
$typhoon = "$hub/models--typhoon-ai--typhoon-asr-realtime/snapshots/2c58a30ba9a3bf92d095a5df91bec6996f04c3a1/typhoon-asr-realtime.nemo"
$poopey = "$hub/models--paxalabs--paxa-poopeyasr-50m/snapshots/8663a4bceb31ca0c7993a786dd1ea7fbb418c220"

$models = Join-Path $DataHome "data/models"
$work = Join-Path $models ".export"

# Runs a shell command in the asr image, with the models read-only and no network.
function Invoke-Asr([string]$command) {
    docker run --rm --network none --entrypoint sh -v "${volume}:/models:ro" -v "${work}:/out" $image -c $command
    if ($LASTEXITCODE -ne 0) { throw "The export failed (see above)." }
}

function Export-Model([string]$name, [string]$command) {
    $target = Join-Path $models $name
    if (Test-Path "$target/model.safetensors") { Write-Output "$name is there already."; return }
    Invoke-Asr $command
    # Renamed only when complete, so that a half export is never used.
    if (Test-Path $target) { Remove-Item -Recurse -Force $target }
    Move-Item (Join-Path $work $name) $target
    Write-Output "$name is ready."
}

if ((Test-Path "$models/typhoon-asr-realtime/model.safetensors") -and
    (Test-Path "$models/paxa-poopeyasr-50m/model.safetensors")) {
    Write-Output "Both speech models are in $models already."
    exit 0
}

$ready = $false
if (Get-Command docker -ErrorAction SilentlyContinue) {
    docker image inspect $image --format "{{.Id}}" | Out-Null
    $ready = $LASTEXITCODE -eq 0
}
if (-not $ready) {
    if (Test-Path "$models/typhoon-asr-realtime/model.safetensors") {
        Write-Output "Typhoon is there. PoopeyASR is not; to add it, start Docker with the $image image and run this again."
        exit 0
    }
    throw "The image $image is missing. Build it and start it once, so that it downloads the models: docker compose --env-file .env -f infra/docker-compose.yml up -d --build asr"
}

if (Test-Path $work) { Remove-Item -Recurse -Force $work }
New-Item -ItemType Directory -Force $work | Out-Null
try {
    Invoke-WebRequest -UseBasicParsing $tool -OutFile "$work/export_weights.py"
    if ((Get-FileHash "$work/export_weights.py").Hash -ne $toolHash) { throw "export_weights.py is not the file we tested." }

    Export-Model "typhoon-asr-realtime" "python /out/export_weights.py $typhoon /out/typhoon-asr-realtime"

    # Its weights are gated, so they are in the volume only if you asked for them (services/asr/README.md).
    docker run --rm --network none --entrypoint sh -v "${volume}:/models:ro" $image -c "test -f $poopey/model.safetensors"
    if ($LASTEXITCODE -eq 0) {
        Export-Model "paxa-poopeyasr-50m" "mkdir /out/paxa-poopeyasr-50m && cp -L $poopey/config.json $poopey/model.safetensors /out/paxa-poopeyasr-50m/"
    } else {
        Write-Output "PoopeyASR is not in the volume, so only Typhoon is installed."
    }
} finally {
    Remove-Item -Recurse -Force $work
}
