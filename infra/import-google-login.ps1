# Copies Nano's Google login out of the Docker volume, so that you need not approve access again.
# The volume is only read, and files that are there already are never overwritten.
param([string]$DataHome = (Resolve-Path "$PSScriptRoot/..").Path)
$ErrorActionPreference = "Stop"
$DataHome = (Resolve-Path $DataHome).Path # Docker needs the full path

$target = Join-Path $DataHome "data/google/credentials"
if (Get-ChildItem "$target/*" -ErrorAction SilentlyContinue) {
    throw "There is a login in $target already; nothing was copied."
}
New-Item -ItemType Directory -Force $target | Out-Null
docker run --rm --network none --entrypoint sh -v "infra_google-creds:/from:ro" -v "${target}:/to" infra-workspace-mcp -c "cp /from/credentials/*.json /to/"
if ($LASTEXITCODE -ne 0) { throw "The copy failed (see above)." }
Write-Output "Copied $(@(Get-ChildItem "$target/*.json").Count) file(s)."
