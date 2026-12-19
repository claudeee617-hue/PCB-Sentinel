import os
import stat
import tempfile
from pathlib import Path

import pytest

# Set the API data directory before the app is imported.
os.environ.setdefault("PCB_SENTINEL_DATA", tempfile.mkdtemp(prefix="pcb_sentinel_test_data_"))
# Remember user-provided real tools for tests/test_real_tools.py, then hide them from every other test.
REAL_NGSPICE = os.environ.pop("PCB_SENTINEL_NGSPICE", None)
REAL_KICAD_CLI = os.environ.pop("PCB_SENTINEL_KICAD_CLI", None)

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_ZIP = ROOT / "samples" / "DemoBoard.zip"


@pytest.fixture(scope="session")
def sample_zip() -> Path:
    if not SAMPLE_ZIP.exists():
        import subprocess
        import sys
        subprocess.run([sys.executable, str(ROOT / "samples" / "make_sample.py")], check=True)
    return SAMPLE_ZIP


@pytest.fixture()
def fake_ngspice(tmp_path, monkeypatch) -> Path:
    script = tmp_path / "ngspice"
    script.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = \"--version\" ]; then echo 'ngspice-40'; exit 0; fi\n"
        "CIR=\"\"\n"
        "for a in \"$@\"; do\n"
        "  case \"$a\" in *.cir) CIR=\"$a\" ;; esac\n"
        "done\n"
        "W=$(sed -n 's/^wrdata \\([^ ]*\\).*/\\1/p' \"$CIR\")\n"
        "awk 'BEGIN { for (i=0;i<=20;i++) { t=i*0.0005; printf \"%.6f 1.0 %.6f %.6f\\n\", t, t, 1-exp(-t/0.0001) } }' > \"$W\"\n"
        "exit 0\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PCB_SENTINEL_NGSPICE", str(script))
    return script


@pytest.fixture()
def no_external_tools(monkeypatch):
    """Hide kicad-cli/ngspice so tests asserting BLOCKED states are hermetic on any machine."""
    monkeypatch.delenv("PCB_SENTINEL_NGSPICE", raising=False)
    monkeypatch.delenv("PCB_SENTINEL_KICAD_CLI", raising=False)
    monkeypatch.setattr("shutil.which", lambda *a, **k: None)
