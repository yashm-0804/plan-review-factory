"""DEP-1: the Docker files keep secrets and run output out of the image."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ignore_lines():
    return [x.strip() for x in (ROOT / ".dockerignore").read_text().splitlines() if x.strip() and not x.startswith("#")]


def test_dockerignore_excludes_secrets_and_run_output():
    lines = _ignore_lines()
    for needed in (".env", ".env.*", "out", "cache", ".git", ".venv"):
        assert needed in lines, f"{needed} must be in .dockerignore"
    # only the example file is let back in; a committed sample (samples/) must not be ignored; the cache rule is top-level only
    assert [x for x in lines if x.startswith("!")] == ["!.env.example"]
    assert not any(x.rstrip("/").startswith("samples") for x in lines)
    assert "**/cache" not in lines and "cache/**" not in lines


def test_dockerfile_copies_no_env_and_sets_no_key():
    text = (ROOT / "Dockerfile").read_text()
    code = "\n".join(x for x in text.splitlines() if not x.lstrip().startswith("#"))
    assert not re.search(r"COPY[^\n]*\.env(?!\.example)", code)
    assert not re.search(r"(KEY|TOKEN|SECRET)\s*=", code)
    assert "--frozen" in code and "ENTRYPOINT" in code and "USER prf" in code and "--mode\", \"replay" in code
    assert "uv:0.11.25" in code  # pinned
