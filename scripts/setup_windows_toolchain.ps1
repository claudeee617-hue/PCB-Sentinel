# PCB Sentinel Windows toolchain setup (KiCad 10 + standalone ngspice 47).
# Run from a PowerShell window in the repository root:
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup_windows_toolchain.ps1
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$KiCadDownloadPage = "https://www.kicad.org/download/windows/"
$NgspiceArchiveUrl = "https://sourceforge.net/projects/ngspice/files/ng-spice-rework/47/ngspice-47_64.7z/download"
$NgspiceSha256 = "59225971bd68cdd1199443649aa4615a9e6d684933f205ab49006a3942518f5a"
$LocalTools = Join-Path $env:LOCALAPPDATA "PCB-Sentinel\tools"
$NgspiceHome = Join-Path $LocalTools "ngspice-47"

Write-Host ""
Write-Host "PCB Sentinel — Windows toolchain setup" -ForegroundColor Cyan
Write-Host "Repository: $RepoRoot"

# KiCad is a large, signed vendor installer. Do not silently download or run it.
$ProgramRoots = @(
    [Environment]::GetEnvironmentVariable("ProgramW6432"),
    [Environment]::GetEnvironmentVariable("ProgramFiles"),
    [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
) | Where-Object { $_ } | Select-Object -Unique

$KiCadCandidates = @()
foreach ($root in $ProgramRoots) {
    $KiCadCandidates += Join-Path $root "KiCad\10.0\bin\kicad-cli.exe"
}
if ($env:LOCALAPPDATA) {
    $KiCadCandidates += Join-Path $env:LOCALAPPDATA "Programs\KiCad\10.0\bin\kicad-cli.exe"
}
$PathKiCad = Get-Command "kicad-cli.exe" -ErrorAction SilentlyContinue
if ($PathKiCad) { $KiCadCandidates += $PathKiCad.Source }
$KiCadCandidates = $KiCadCandidates | Select-Object -Unique

$kicadCli = $null
$kicadVersion = ""
foreach ($candidate in $KiCadCandidates) {
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
    try {
        $versionOutput = (& $candidate version 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $versionOutput -match '(?<!\d)10\.\d+(?:\.\d+)?') {
            $kicadCli = (Resolve-Path -LiteralPath $candidate).Path
            $kicadVersion = $Matches[0]
            break
        }
    } catch {
        Write-Warning "Could not execute $candidate : $($_.Exception.Message)"
    }
}

if (-not $kicadCli) {
    Write-Warning "KiCad 10 CLI was not found. Open the official Windows download page and install KiCad 10.0.9."
    Start-Process $KiCadDownloadPage
    Write-Host "After installing KiCad 10, run this script again." -ForegroundColor Yellow
    exit 2
}

Write-Host "KiCad CLI: $kicadVersion ($kicadCli)" -ForegroundColor Green

# Prefer an ngspice executable already present beside KiCad or on PATH.
$NgspiceCandidates = @()
foreach ($root in $ProgramRoots) {
    $NgspiceCandidates += Join-Path $root "KiCad\10.0\bin\ngspice.exe"
    $NgspiceCandidates += Join-Path $root "ngspice\bin\ngspice.exe"
}
$NgspiceCandidates += Join-Path $env:SystemDrive "Spice64\bin\ngspice.exe"
$NgspiceCandidates += Join-Path $NgspiceHome "Spice64\bin\ngspice.exe"
$NgspiceCandidates += Join-Path $NgspiceHome "bin\ngspice.exe"
$NgspiceCandidates += Join-Path $NgspiceHome "ngspice.exe"
$PathNgspice = Get-Command "ngspice.exe" -ErrorAction SilentlyContinue
if ($PathNgspice) { $NgspiceCandidates += $PathNgspice.Source }
$NgspiceCandidates = $NgspiceCandidates | Select-Object -Unique

$ngspiceExe = $null
foreach ($candidate in $NgspiceCandidates) {
    if (Test-Path -LiteralPath $candidate -PathType Leaf) {
        $ngspiceExe = (Resolve-Path -LiteralPath $candidate).Path
        break
    }
}

if (-not $ngspiceExe) {
    Write-Host "Standalone ngspice was not found. Downloading the stable ngspice 47 Windows 64-bit build..." -ForegroundColor Yellow
    $venvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        throw "The project .venv Python was not found at $venvPython. Create the existing PCB Sentinel .venv and rerun this script."
    }

    New-Item -ItemType Directory -Path $LocalTools -Force | Out-Null
    $archive = Join-Path $env:TEMP "ngspice-47_64.7z"
    Invoke-WebRequest -Uri $NgspiceArchiveUrl -OutFile $archive -UseBasicParsing
    $actualHash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne $NgspiceSha256) {
        Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
        throw "ngspice archive SHA-256 mismatch. Expected $NgspiceSha256; received $actualHash. Archive was not extracted."
    }

    # py7zr is installed into the existing project .venv solely to unpack the verified 7z archive.
    & $venvPython -m pip install --disable-pip-version-check py7zr
    if ($LASTEXITCODE -ne 0) { throw "Could not install the 7z extraction helper into the project .venv." }
    New-Item -ItemType Directory -Path $NgspiceHome -Force | Out-Null
    $extractCode = @"
import sys
import py7zr
with py7zr.SevenZipFile(sys.argv[1], "r") as archive:
    archive.extractall(path=sys.argv[2])
"@
    & $venvPython -c $extractCode $archive $NgspiceHome
    if ($LASTEXITCODE -ne 0) { throw "Could not extract the verified ngspice 47 archive." }
    Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue

    $found = Get-ChildItem -LiteralPath $NgspiceHome -Filter "ngspice.exe" -File -Recurse | Select-Object -First 1
    if (-not $found) { throw "ngspice.exe was not present after extracting the verified archive." }
    $ngspiceExe = $found.FullName
}

$ngspiceVersionOutput = (& $ngspiceExe --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $ngspiceVersionOutput -notmatch '(?i)ngspice[- ]?47') {
    throw "The discovered ngspice executable did not report ngspice 47. Output: $ngspiceVersionOutput"
}

# Persist only user-scoped executable overrides; this requires no administrator rights.
[Environment]::SetEnvironmentVariable("PCB_SENTINEL_KICAD_CLI", $kicadCli, "User")
[Environment]::SetEnvironmentVariable("PCB_SENTINEL_NGSPICE", $ngspiceExe, "User")
$env:PCB_SENTINEL_KICAD_CLI = $kicadCli
$env:PCB_SENTINEL_NGSPICE = $ngspiceExe

Write-Host "ngspice: $ngspiceExe" -ForegroundColor Green
Write-Host ($ngspiceVersionOutput -split [Environment]::NewLine | Where-Object { $_ -match '(?i)ngspice[- ]?47' } | Select-Object -First 1)

$sentinel = Join-Path $RepoRoot ".venv\Scripts\pcb-sentinel.exe"
if (Test-Path -LiteralPath $sentinel -PathType Leaf) {
    Write-Host ""
    Write-Host "Running pcb-sentinel doctor..." -ForegroundColor Cyan
    & $sentinel doctor
    if ($LASTEXITCODE -ne 0) { throw "pcb-sentinel doctor returned exit code $LASTEXITCODE." }
} else {
    Write-Warning "pcb-sentinel.exe was not found in .venv\Scripts; install the project with .venv\Scripts\python.exe -m pip install -e .[dev] and rerun doctor."
}

Write-Host ""
Write-Host "Tool paths were saved for your Windows user." -ForegroundColor Green
Write-Host "Restart the currently running PCB Sentinel server so it receives the updated environment."
Write-Host "Then open the dashboard Toolchain panel and click Run self-test."
