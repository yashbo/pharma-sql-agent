import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def database():
    if not (ROOT / "data" / "pharma.db").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "build_db.py")], check=True)
