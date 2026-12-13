from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = sorted((ROOT / "scripts").glob("*.ps1"))


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_powershell_scripts_have_utf8_bom(script: Path) -> None:
    # Windows PowerShell 5.1 reads BOM-less files with the system ANSI code page,
    # which turns Chinese/Japanese text into syntax errors on non-Chinese Windows.
    assert script.read_bytes().startswith(b"\xef\xbb\xbf"), f"{script.name} must be saved as UTF-8 with BOM"
