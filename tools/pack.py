import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
WANTED = ["pilot", "pyproject.toml", "uv.lock", "README.md", "LICENSE", "installer/setup.ps1", "assets/logo.ico"]
TARGET = ROOT / "dist" / "PilotDive-Update.zip"

TARGET.parent.mkdir(exist_ok=True)
files = subprocess.run(["git", "ls-files", *WANTED], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split()
with zipfile.ZipFile(TARGET, "w", zipfile.ZIP_DEFLATED) as pack:
    for name in files:
        pack.write(ROOT / name, name)
print(TARGET, len(files), "files", TARGET.stat().st_size)
