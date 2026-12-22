# PCB Sentinel Windows toolchain setup (any KiCad CLI + ngspice).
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
Write-Host "PCB Sentinel - Windows toolchain setup" -ForegroundColor Cyan
Write-Host "Repository: $RepoRoot"

# KiCad is a large, signed vendor installer. Do not silently download or run it.
$ProgramRoots = @(
    [Environment]::GetEnvironmentVariable("ProgramW6432"),
    [Environment]::GetEnvironmentVariable("ProgramFiles"),
    [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
) | Where-Object { $_ } | Select-Object -Unique

$KiCadCandidates = @()
foreach ($root in $ProgramRoots) {
    $KiCadBase = Join-Path $root "KiCad"
    $KiCadCandidates += @(Get-ChildItem -Path (Join-Path $KiCadBase "*\bin\kicad-cli.exe") -File -ErrorAction SilentlyContinue |
        ForEach-Object { $_.FullName })
    $KiCadCandidates += Join-Path $KiCadBase "bin\kicad-cli.exe"
    # Common paths remain explicit for diagnostics; newer folders are found by wildcard above.
    foreach ($versionFolder in @("12.0", "11.0", "10.1", "10.0", "9.0", "8.0", "7.0")) {
        $KiCadCandidates += Join-Path $KiCadBase "$versionFolder\bin\kicad-cli.exe"
    }
}
if ($env:LOCALAPPDATA) {
    $UserKiCadBase = Join-Path $env:LOCALAPPDATA "Programs\KiCad"
    $KiCadCandidates += @(Get-ChildItem -Path (Join-Path $UserKiCadBase "*\bin\kicad-cli.exe") -File -ErrorAction SilentlyContinue |
        ForEach-Object { $_.FullName })
    $KiCadCandidates += Join-Path $UserKiCadBase "bin\kicad-cli.exe"
}

# Some Windows installs use a per-user custom root instead of Program Files.
# Look up registered locations and the folder containing the registered GUI executable.
$UninstallKeys = @(
    "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
    "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*"
)
function Get-OptionalRegistryValue {
    param(
        [Parameter(Mandatory = $true)][object]$InputObject,
        [Parameter(Mandatory = $true)][string]$Name
    )
    $property = $InputObject.PSObject.Properties[$Name]
    if ($null -eq $property -or $null -eq $property.Value) {
        return ""
    }
    return [string]$property.Value
}

# Uninstall registry keys are not a uniform schema. Many products do not expose
# DisplayName, InstallLocation, or DisplayIcon; StrictMode requires safe lookup.
$RegisteredKiCad = @(Get-ItemProperty -Path $UninstallKeys -ErrorAction SilentlyContinue |
    Where-Object {
        $displayName = Get-OptionalRegistryValue -InputObject $_ -Name "DisplayName"
        $displayName -match '^KiCad(\s|$)'
    })

foreach ($installation in $RegisteredKiCad) {
    $installRoot = Get-OptionalRegistryValue -InputObject $installation -Name "InstallLocation"
    if (-not [string]::IsNullOrWhiteSpace($installRoot)) {
        $KiCadCandidates += Join-Path $installRoot "bin\kicad-cli.exe"
        $KiCadCandidates += Join-Path $installRoot "kicad-cli.exe"
    }

    $displayIcon = Get-OptionalRegistryValue -InputObject $installation -Name "DisplayIcon"
    if (-not [string]::IsNullOrWhiteSpace($displayIcon)) {
        $commaIndex = $displayIcon.LastIndexOf(',')
        if ($commaIndex -gt 0) {
            $iconIndexText = $displayIcon.Substring($commaIndex + 1)
            if ($iconIndexText -match '^\d+$') {
                $displayIcon = $displayIcon.Substring(0, $commaIndex)
            }
        }
        $iconPath = $displayIcon.Trim('"')
        if (Test-Path -LiteralPath $iconPath -PathType Leaf) {
            $iconDirectory = Split-Path -Parent $iconPath
            $KiCadCandidates += Join-Path $iconDirectory "kicad-cli.exe"
        }
    }
}

$PathKiCad = Get-Command "kicad-cli.exe" -ErrorAction SilentlyContinue
if ($PathKiCad) { $KiCadCandidates += $PathKiCad.Source }
$KiCadCandidates = $KiCadCandidates | Where-Object { $_ } | Select-Object -Unique

$kicadCli = $null
$kicadVersion = ""
$availableKiCad = @()

foreach ($candidate in $KiCadCandidates) {
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
    try {
        $versionOutput = (& $candidate version 2>&1 | Out-String).Trim()
        $versionMatch = [regex]::Match($versionOutput, '(?<!\d)(\d+\.\d+(?:\.\d+)?)(?![\d.])')
        if ($LASTEXITCODE -eq 0 -and $versionMatch.Success) {
            $candidateVersion = [version]$versionMatch.Groups[1].Value
            $availableKiCad += [pscustomobject]@{
                Path = (Resolve-Path -LiteralPath $candidate).Path
                Version = $candidateVersion
            }
        } elseif ($LASTEXITCODE -eq 0) {
            Write-Warning "Could not parse a KiCad CLI version from $candidate. Output: $versionOutput"
        }
    } catch {
        Write-Warning "Could not execute $candidate : $($_.Exception.Message)"
    }
}

if ($availableKiCad.Count -gt 0) {
    $selectedKiCad = $availableKiCad | Sort-Object Version -Descending | Select-Object -First 1
    $kicadCli = $selectedKiCad.Path
    $kicadVersion = $selectedKiCad.Version.ToString()
}

if (-not $kicadCli) {
    Write-Warning "No working KiCad CLI was detected. KiCad CLI is required for native ERC/DRC and native exports, but PCB Sentinel's internal checks can still run."
    if ($RegisteredKiCad.Count -gt 0) {
        foreach ($installation in $RegisteredKiCad) {
            Write-Host ("Registered KiCad: {0} version {1}; InstallLocation: {2}; DisplayIcon: {3}" -f
                (Get-OptionalRegistryValue -InputObject $installation -Name "DisplayName"),
                (Get-OptionalRegistryValue -InputObject $installation -Name "DisplayVersion"),
                (Get-OptionalRegistryValue -InputObject $installation -Name "InstallLocation"),
                (Get-OptionalRegistryValue -InputObject $installation -Name "DisplayIcon")) -ForegroundColor Yellow
        }
    }
    Write-Host "Open the official KiCad Windows page and install any official release that includes kicad-cli. The installer will not be run automatically." -ForegroundColor Yellow
    Start-Process $KiCadDownloadPage
    exit 2
}

Write-Host "KiCad CLI: $kicadVersion ($kicadCli)" -ForegroundColor Green

# Prefer a working ngspice executable bundled with any installed KiCad release,
# then common standalone locations, and finally a user-installed ngspice package.
$NgspiceCandidates = @()
if ($kicadCli) {
    $NgspiceCandidates += Join-Path (Split-Path -Parent $kicadCli) "ngspice.exe"
}
foreach ($root in $ProgramRoots) {
    $KiCadBase = Join-Path $root "KiCad"
    $NgspiceCandidates += @(Get-ChildItem -Path (Join-Path $KiCadBase "*\bin\ngspice.exe") -File -ErrorAction SilentlyContinue |
        ForEach-Object { $_.FullName })
    $NgspiceCandidates += Join-Path $KiCadBase "bin\ngspice.exe"
    $NgspiceCandidates += Join-Path $root "ngspice\bin\ngspice.exe"
}
$NgspiceCandidates += Join-Path $env:SystemDrive "Spice64\bin\ngspice.exe"
$NgspiceCandidates += Join-Path $NgspiceHome "Spice64\bin\ngspice.exe"
$NgspiceCandidates += Join-Path $NgspiceHome "bin\ngspice.exe"
$NgspiceCandidates += Join-Path $NgspiceHome "ngspice.exe"
$NgspiceCandidates += @(Get-ChildItem -Path (Join-Path $LocalTools "*") -Filter "ngspice.exe" -File -Recurse -ErrorAction SilentlyContinue |
    ForEach-Object { $_.FullName })
$PathNgspice = Get-Command "ngspice.exe" -ErrorAction SilentlyContinue
if ($PathNgspice) { $NgspiceCandidates += $PathNgspice.Source }
$NgspiceCandidates = $NgspiceCandidates | Where-Object { $_ } | Select-Object -Unique

$ngspiceExe = $null
$ngspiceVersionOutput = ""
foreach ($candidate in $NgspiceCandidates) {
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
    try {
        $candidateOutput = (& $candidate --version 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $candidateOutput -match '(?i)ngspice[- ]?\d+(?:\.\d+)*') {
            $ngspiceExe = (Resolve-Path -LiteralPath $candidate).Path
            $ngspiceVersionOutput = $candidateOutput
            break
        }
        Write-Warning "Ignoring non-working ngspice candidate $candidate."
    } catch {
        Write-Warning "Could not execute ngspice candidate $candidate : $($_.Exception.Message)"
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
    $extractCode = 'import sys, py7zr; z=py7zr.SevenZipFile(sys.argv[1], "r"); z.extractall(path=sys.argv[2]); z.close()'
    & $venvPython -c $extractCode $archive $NgspiceHome
    if ($LASTEXITCODE -ne 0) { throw "Could not extract the verified ngspice 47 archive." }
    Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue

    $found = Get-ChildItem -LiteralPath $NgspiceHome -Filter "ngspice.exe" -File -Recurse | Select-Object -First 1
    if (-not $found) { throw "ngspice.exe was not present after extracting the verified archive." }
    $ngspiceExe = $found.FullName
}

$ngspiceVersionOutput = (& $ngspiceExe --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $ngspiceVersionOutput -notmatch '(?i)ngspice[- ]?\d+(?:\.\d+)*') {
    throw "The discovered ngspice executable did not report a valid version. Output: $ngspiceVersionOutput"
}

# Persist only user-scoped executable overrides; this requires no administrator rights.
[Environment]::SetEnvironmentVariable("PCB_SENTINEL_KICAD_CLI", $kicadCli, "User")
[Environment]::SetEnvironmentVariable("PCB_SENTINEL_NGSPICE", $ngspiceExe, "User")
$env:PCB_SENTINEL_KICAD_CLI = $kicadCli
$env:PCB_SENTINEL_NGSPICE = $ngspiceExe

Write-Host "ngspice: $ngspiceExe" -ForegroundColor Green
Write-Host ($ngspiceVersionOutput -split [Environment]::NewLine | Where-Object { $_ -match '(?i)ngspice[- ]?\d+(?:\.\d+)*' } | Select-Object -First 1)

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
Write-Host 'Then open the dashboard Toolchain panel and click Run self-test.'
