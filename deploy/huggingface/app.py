"""Hugging Face Space launcher for the Plan Review Factory live demo (hosted mode: replay only, no API keys).

What this does: the Space uses Hugging Face's free CPU through the Gradio SDK, which runs this file; Gradio itself is
not used. This file downloads the public GitHub repository at a fixed commit (COMMIT), installs its exact locked
dependencies with uv (the same versions as on our machines, so plans are drawn pixel for pixel the same and the saved
model answers still match them), and then starts the project's own demo server in hosted mode on port 7860.
What it reads: https://codeload.github.com/yashm-0804/plan-review-factory at COMMIT; PyPI for the locked packages.
What it writes: the repository under ./prf/ and its virtual environment under ./prf/.venv/.
"""

import io
import os
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

REPO = "yashm-0804/plan-review-factory"
COMMIT = "main"  # set to the exact commit to run when deploying
HERE = Path(__file__).resolve().parent
DEST = HERE / "prf"


def fetch() -> None:
    if (DEST / "pyproject.toml").exists():
        return
    url = f"https://codeload.github.com/{REPO}/tar.gz/{COMMIT}"
    print(f"Downloading {url}", flush=True)
    with urllib.request.urlopen(url, timeout=600) as r:
        data = r.read()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        top = t.getmembers()[0].name.split("/")[0]
        t.extractall(HERE, filter="data")
    (HERE / top).rename(DEST)


def main() -> None:
    fetch()
    env = dict(os.environ, PRF_DEMO_HOSTED="1", PORT="7860", UV_LINK_MODE="copy", PYTHONUNBUFFERED="1",
               MPLCONFIGDIR="/tmp/matplotlib", UV_CACHE_DIR="/tmp/uv-cache")
    print("Installing the locked dependencies with uv", flush=True)
    subprocess.run([sys.executable, "-m", "uv", "sync", "--frozen", "--no-dev"], cwd=DEST, env=env, check=True)
    os.chdir(DEST)
    os.execve(str(DEST / ".venv" / "bin" / "prf"), ["prf", "demo", "--hosted"], env)


if __name__ == "__main__":
    main()
