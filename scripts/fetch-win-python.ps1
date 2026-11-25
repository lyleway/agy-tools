<#
.SYNOPSIS
Stages a trimmed portable CPython 3.12 runtime (python-build-standalone) into desktop/src-tauri/build/win-python.
#>
[CmdletBinding()]
param(
    [ValidateSet("x86_64", "aarch64")]
    [string]$Arch = "x86_64",
    [string]$OutDir = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $OutDir = Join-Path $RepoRoot "desktop\src-tauri\build\win-python"
}

$ReleaseTag = "20250317"
$PythonVersion = "3.12.9"
$TargetTriple = if ($Arch -eq "aarch64") { "aarch64-pc-windows-msvc" } else { "x86_64-pc-windows-msvc" }
$AssetName = "cpython-${PythonVersion}+${ReleaseTag}-${TargetTriple}-install_only_stripped.tar.gz"
$BaseUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/${ReleaseTag}"
$AssetUrl = "${BaseUrl}/${AssetName}"
$SumsUrl = "${BaseUrl}/SHA256SUMS"

if ((Test-Path (Join-Path $OutDir "python.exe"))) {
    Write-Host "Portable Python already staged at $OutDir"
    exit 0
}

$StageRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("agy-winpy-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $StageRoot -Force | Out-Null

try {
    $ArchivePath = Join-Path $StageRoot $AssetName
    $SumsPath = Join-Path $StageRoot "SHA256SUMS"

    Write-Host "Downloading $AssetName..."
    & curl.exe -fSL --retry 3 --connect-timeout 15 --max-time 180 $SumsUrl -o $SumsPath
    if ($LASTEXITCODE -ne 0) { throw "Failed to download SHA256SUMS" }
    & curl.exe -fSL --retry 3 --connect-timeout 15 --max-time 180 $AssetUrl -o $ArchivePath
    if ($LASTEXITCODE -ne 0) { throw "Failed to download $AssetName" }

    $ExpectedLine = Get-Content $SumsPath | Where-Object { $_ -match ([regex]::Escape($AssetName) + "$") } | Select-Object -First 1
    if (-not $ExpectedLine) { throw "Checksum entry not found for $AssetName" }
    $ExpectedHash = ($ExpectedLine -split '\s+')[0].ToLowerInvariant()
    $ActualHash = (Get-FileHash -Path $ArchivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($ActualHash -ne $ExpectedHash) {
        throw "SHA-256 mismatch for ${AssetName}: expected $ExpectedHash, got $ActualHash"
    }

    $ExtractDir = Join-Path $StageRoot "extract"
    New-Item -ItemType Directory -Path $ExtractDir -Force | Out-Null
    & tar.exe -xzf $ArchivePath -C $ExtractDir
    if ($LASTEXITCODE -ne 0) { throw "Failed to extract $AssetName" }

    $PySrc = Join-Path $ExtractDir "python"
    if (-not (Test-Path (Join-Path $PySrc "python.exe"))) {
        throw "Unexpected archive layout: missing python/python.exe"
    }

    # Trim heavy GUI/test/packaging modules not used by agylib.
    foreach ($Rel in @(
        "Lib\tkinter",
        "Lib\idlelib",
        "Lib\turtledemo",
        "Lib\turtle.py",
        "Lib\ensurepip",
        "Lib\venv",
        "Lib\test",
        "Lib\unittest\test",
        "tcl",
        "Doc",
        "include",
        "libs",
        "Scripts"
    )) {
        $Target = Join-Path $PySrc $Rel
        if (Test-Path $Target) {
            Remove-Item -Path $Target -Recurse -Force -ErrorAction SilentlyContinue
        }
    }

    if (Test-Path $OutDir) {
        Remove-Item -Path $OutDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path (Split-Path -Parent $OutDir) -Force | Out-Null
    Move-Item -Path $PySrc -Destination $OutDir

    $VersionLine = & (Join-Path $OutDir "python.exe") -c "import sqlite3, ctypes, ssl, sys; print(sys.version.split()[0])"
    if ($LASTEXITCODE -ne 0) { throw "Staged portable Python failed smoke check" }
    Write-Host "Staged portable Python $VersionLine at $OutDir"
}
finally {
    if (Test-Path $StageRoot) {
        Remove-Item -Path $StageRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
