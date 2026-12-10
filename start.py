"""Install local dependencies on first launch, build the UI and run one local service."""

import hashlib
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FRONT = ROOT / "frontend"
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def digest(paths):
    result = hashlib.sha256()
    for path in sorted(paths):
        result.update(path.relative_to(ROOT).as_posix().encode())
        result.update(path.read_bytes())
    return result.hexdigest()


def ensure(stamp, files, command, cwd, ready=True):
    checksum = digest(files)
    if ready and stamp.exists() and stamp.read_text() == checksum:
        return
    subprocess.run(command, check=True, cwd=cwd)
    stamp.write_text(checksum)


def main():
    if sys.version_info < (3, 11):
        sys.exit("Требуется Python 3.11 или новее")
    if not PYTHON.exists():
        venv.create(VENV, with_pip=True)
    req = ROOT / "backend/requirements.txt"
    ensure(VENV / ".chesslab-python", [req], [PYTHON, "-m", "pip", "install", "-r", req], ROOT)
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        sys.exit("Установите Node.js 22 LTS или новее вместе с npm")
    manifests = [FRONT / "package.json", FRONT / "package-lock.json"]
    ensure(
        VENV / ".chesslab-node",
        manifests,
        [npm, "ci", "--no-audit", "--no-fund"],
        FRONT,
        (FRONT / "node_modules/vite/package.json").exists(),
    )
    inputs = [p for p in (FRONT / "src").rglob("*") if p.is_file()]
    inputs += manifests + [p for p in FRONT.iterdir() if p.suffix in (".ts", ".cjs", ".html", ".json")]
    ensure(
        VENV / ".chesslab-ui",
        inputs,
        [npm, "run", "build"],
        FRONT,
        (FRONT / "dist/index.html").exists(),
    )
    print("ChessLab: http://127.0.0.1:8765  •  Остановка: Ctrl+C", flush=True)
    try:
        return subprocess.call(
            [PYTHON, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765"],
            cwd=ROOT / "backend",
        )
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
