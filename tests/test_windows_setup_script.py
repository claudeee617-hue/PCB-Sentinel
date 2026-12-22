from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_windows_setup_uses_official_releases_and_verifies_ngspice_archive():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert "https://www.kicad.org/download/windows/" in script
    assert "https://sourceforge.net/projects/ngspice/files/ng-spice-rework/47/ngspice-47_64.7z/download" in script
    assert "59225971bd68cdd1199443649aa4615a9e6d684933f205ab49006a3942518f5a" in script
    assert "Get-FileHash" in script


def test_windows_setup_only_persists_user_scoped_tool_overrides():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert '[Environment]::SetEnvironmentVariable("PCB_SENTINEL_KICAD_CLI", $kicadCli, "User")' in script
    assert '[Environment]::SetEnvironmentVariable("PCB_SENTINEL_NGSPICE", $ngspiceExe, "User")' in script
    assert "Invoke-Expression" not in script
    assert "Start-Process" in script

def test_windows_setup_uses_powershell_51_safe_python_argument():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert '$extractCode = \'import sys, py7zr;' in script
    assert 'sys.argv[1], "r")' in script
    assert '& $venvPython -c $extractCode $archive $NgspiceHome' in script
    assert '$extractCode = @"' not in script

def test_windows_setup_script_is_ascii_for_windows_powershell_51():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert all(ord(character) < 128 for character in script)

def test_windows_setup_discovers_kicad_from_registered_custom_install_location():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert "HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*" in script
    assert 'Get-OptionalRegistryValue -InputObject $installation -Name "InstallLocation"' in script
    assert 'Get-OptionalRegistryValue -InputObject $installation -Name "DisplayIcon"' in script
    assert 'Join-Path $installRoot "bin\\kicad-cli.exe"' in script
    assert 'Join-Path $iconDirectory "kicad-cli.exe"' in script
    assert 'KiCadBase "*\\bin\\kicad-cli.exe"' in script
    assert "Start-Process $KiCadDownloadPage" in script
    assert "any official release that includes kicad-cli" in script


def test_windows_setup_has_no_fixed_kicad_version_allowlist():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert r"'(?<!\d)(\d+\.\d+(?:\.\d+)?)(?![\d.])'" in script
    assert "$availableKiCad | Sort-Object Version -Descending" in script
    assert "minimumKiCadVersion" not in script
    assert "maximumKiCadVersion" not in script
    assert "10.0.0 through 10.0.9" not in script
    assert "KiCad 10.0.x release" not in script


def test_windows_setup_version_detection_accepts_old_current_and_future_releases():
    import re

    version_pattern = re.compile(r"(?<!\d)(\d+\.\d+(?:\.\d+)?)(?![\d.])")

    def detected(output):
        match = version_pattern.search(output)
        return match.group(1) if match else None

    for version in ("7.0.11", "8.0.0", "9.0.3", "10.0.10", "10.1.0", "11.0.0", "12.2.3"):
        assert detected("KiCad " + version) == version
    assert detected("KiCad 11.0.0-rc1") == "11.0.0"


def test_windows_setup_accepts_any_reported_ngspice_version_and_keeps_verified_fallback():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert r"candidateOutput -match '(?i)ngspice[- ]?\d+(?:\.\d+)*'" in script
    assert r"ngspiceVersionOutput -notmatch '(?i)ngspice[- ]?\d+(?:\.\d+)*'" in script
    assert "Get-FileHash" in script
    assert "ngspice-47_64.7z/download" in script

def test_windows_setup_registry_discovery_handles_missing_optional_properties():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert "function Get-OptionalRegistryValue" in script
    assert "$InputObject.PSObject.Properties[$Name]" in script
    assert 'Get-OptionalRegistryValue -InputObject $_ -Name "DisplayName"' in script
    assert 'Get-OptionalRegistryValue -InputObject $installation -Name "InstallLocation"' in script
    assert 'Get-OptionalRegistryValue -InputObject $installation -Name "DisplayIcon"' in script
    assert "$_.DisplayName" not in script
    assert "$installation.DisplayName" not in script
    assert "$installation.InstallLocation" not in script
    assert "$installation.DisplayIcon" not in script
    assert "$installation.DisplayVersion" not in script
    assert "$ErrorActionPreference = \"Stop\"" in script
    assert "Set-StrictMode -Version Latest" in script
