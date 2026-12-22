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
    assert "$installation.InstallLocation" in script
    assert "$installation.DisplayIcon" in script
    assert 'Join-Path $installRoot "bin\\kicad-cli.exe"' in script
    assert 'Join-Path $iconDirectory "kicad-cli.exe"' in script
    assert "Start-Process $KiCadDownloadPage" in script
    assert "install a supported KiCad 10.0.x release." in script

def test_windows_setup_accepts_only_kicad_10_0_0_through_10_0_9():
    script = (ROOT / "scripts" / "setup_windows_toolchain.ps1").read_text(encoding="utf-8")
    assert '$minimumKiCadVersion = [version]"10.0.0"' in script
    assert '$maximumKiCadVersion = [version]"10.0.9"' in script
    assert r"'(?<!\d)10\.0\.\d+(?![\d.])'" in script
    assert "$candidateVersion -ge $minimumKiCadVersion -and $candidateVersion -le $maximumKiCadVersion" in script
    assert "KiCad is mandatory for Windows native verification." in script
    assert "install a supported KiCad 10.0.x release" in script


def test_windows_setup_version_range_acceptance_examples():
    import re

    version_pattern = re.compile(r"(?<!\d)10\.0\.\d+(?![\d.])")

    def accepted(output):
        match = version_pattern.search(output)
        if not match:
            return False
        version = tuple(int(part) for part in match.group().split("."))
        return (10, 0, 0) <= version <= (10, 0, 9)

    for patch in range(10):
        assert accepted("KiCad " + f"10.0.{patch}")
    for version in ("9.0.3", "10.1.0", "10.0.10", "11.0.0"):
        assert not accepted("KiCad " + version)

