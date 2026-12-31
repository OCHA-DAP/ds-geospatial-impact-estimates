"""Make the zip that is deployed as the reader app.

    uv run python reader-app/package.py OUT.zip

The zip holds the app, the command it starts (pipelines/delivery.py), the `gie` package's source
and a requirements.txt: the versions in uv.lock, then this project itself, then the web server.
The host installs from it when the zip is deployed, so the reader there runs on the same
versions as the listing job.

It holds no setting and no key. Which app it goes to is not written here: this repository is
public, and the app's address stays out of it.
"""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB_SERVER = "gunicorn==26.0.0"  # the version uv.lock holds, for the viewer's API


def requirements() -> str:
    """The locked versions of what the reader needs, and the project itself, not editable: the
    host builds in one folder and runs from another."""
    command = ["uv", "export", "--no-default-groups", "--no-editable", "--no-hashes", "--frozen"]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    lines = [line for line in done.stdout.splitlines() if not line.lstrip().startswith("#")]
    if "." not in lines:
        raise RuntimeError("uv export did not list the project itself: the reader would be missing")
    return "\n".join([*lines, WEB_SERVER]) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(argv[0])
    files = {
        "app.py": ROOT / "reader-app" / "app.py",
        "pipelines/delivery.py": ROOT / "pipelines" / "delivery.py",
        "pyproject.toml": ROOT / "pyproject.toml",
        "README.md": ROOT / "README.md",
    }
    for path in sorted((ROOT / "src" / "gie").rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            files[path.relative_to(ROOT).as_posix()] = path
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, path in files.items():
            z.write(path, name)
        z.writestr("requirements.txt", requirements())
    print(f"{out}: {len(files) + 1} files, {out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
