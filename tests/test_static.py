from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("pnpm"), reason="pnpm is unavailable")
def test_shipped_app_matches_sources():
    root = Path(__file__).resolve().parents[1]
    subprocess.run(["pnpm", "--dir", "web", "check:app"], cwd=root, check=True)
