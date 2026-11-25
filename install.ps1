<#
.SYNOPSIS
Installs Agy 管家 (desktop app) and optional CLI hook binary on Windows (x64 & arm64).
#>
[CmdletBinding()]
param(
    [switch]$Build,
    [switch]$Help
)

$ErrorActionPreference = "Stop"
$Repo = "lyleway/agy-tools"

if ($Help) {
    @"
Usage: install.ps1 [-Build]

  Default    Download and install Agy 管家 (per-user NSIS setup) from GitHub Releases
  -Build     Build agy-hook.exe + desktop NSIS setup from source (requires pnpm, cargo, cargo-tauri)
"@ | Write-Host
    exit 0
}

$Arch = switch ($env:PROCESSOR_ARCHITECTURE) {
    "ARM64" { "arm64" }
    default { "x64" }
}
$AssetName = "Agy-Manager-Windows-${Arch}-setup.exe"

if (-not $Build) {
    $TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("agy-install-" + [System.Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $TmpDir -Force | Out-Null
    try {
        $SetupPath = Join-Path $TmpDir $AssetName
        $Url = "https://github.com/$Repo/releases/latest/download/$AssetName"
        Write-Host "Downloading $AssetName..."
        & curl.exe -fSL --retry 2 $Url -o $SetupPath
        if ($LASTEXITCODE -ne 0) { throw "Failed to download $Url" }
        Write-Host "Running per-user silent installer..."
        $Proc = Start-Process -FilePath $SetupPath -ArgumentList "/S" -Wait -PassThru
        if ($Proc.ExitCode -ne 0) { throw "Installer exited with code $($Proc.ExitCode)" }
        Write-Host "Done! Launch Agy 管家 from the Start Menu."
    }
    finally {
        if (Test-Path $TmpDir) {
            Remove-Item -Path $TmpDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    exit 0
}

$ScriptDir = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($ScriptDir) -or -not (Test-Path (Join-Path $ScriptDir "desktop\package.json"))) {
    $SrcDir = Join-Path $env:LOCALAPPDATA "agy-tools\src"
    if (Test-Path (Join-Path $SrcDir ".git")) {
        & git -C $SrcDir pull --ff-only
    }
    else {
        New-Item -ItemType Directory -Path (Split-Path -Parent $SrcDir) -Force | Out-Null
        & git clone "https://github.com/$Repo.git" $SrcDir
    }
}
else {
    $SrcDir = $ScriptDir
}

foreach ($Tool in @("pnpm", "cargo")) {
    if (-not (Get-Command $Tool -ErrorAction SilentlyContinue)) {
        throw "$Tool is required for -Build."
    }
}

& cargo build --release --manifest-path (Join-Path $SrcDir "native\agy-hook\Cargo.toml")
if ($LASTEXITCODE -ne 0) { throw "Failed to build agy-hook.exe" }

$FetchArch = if ($Arch -eq "arm64") { "aarch64" } else { "x86_64" }
& (Join-Path $SrcDir "scripts\fetch-win-python.ps1") -Arch $FetchArch

$BinDir = Join-Path $env:LOCALAPPDATA "agy-tools\bin"
New-Item -ItemType Directory -Path $BinDir -Force | Out-Null
Copy-Item (Join-Path $SrcDir "native\agy-hook\target\release\agy-hook.exe") (Join-Path $BinDir "agy-hook.exe") -Force

Push-Location (Join-Path $SrcDir "desktop")
try {
    & pnpm install --frozen-lockfile
    if ($LASTEXITCODE -ne 0) { throw "pnpm install failed" }
    & cargo tauri build --bundles nsis --config src-tauri/tauri.windows.bundle.conf.json
    if ($LASTEXITCODE -ne 0) { throw "cargo tauri build failed" }
}
finally {
    Pop-Location
}

$NsisOut = Get-ChildItem (Join-Path $SrcDir "desktop\src-tauri\target\release\bundle\nsis\*-setup.exe") | Select-Object -First 1
if (-not $NsisOut) { throw "NSIS installer was not generated" }
Write-Host "Installing $($NsisOut.FullName)..."
$Proc = Start-Process -FilePath $NsisOut.FullName -ArgumentList "/S" -Wait -PassThru
if ($Proc.ExitCode -ne 0) { throw "Installer exited with code $($Proc.ExitCode)" }
Write-Host "Done! Installed Agy 管家 from source."
