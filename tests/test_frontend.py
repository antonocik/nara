"""Frontend checks that need Node (the markdown renderer)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("js") / "md_check.mjs"


@pytest.mark.skipif(shutil.which("node") is None, reason="node tidak tersedia")
def test_markdown_renderer_escapes_html() -> None:
    result = subprocess.run(
        ["node", str(SCRIPT)], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stdout + result.stderr
