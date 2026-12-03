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
    # review ARCH-11: the default command replays the committed final run (it used to replay a fake model that was never saved)
    assert 'CMD ["final", "--out", "samples", "--mode", "replay", "--cache-dir", "samples/cache"]' in code
    assert "chown -R prf /app/out /app/samples" in code  # the replay rewrites its report inside samples/


def test_human_check_answer_key_is_never_committed_or_shipped():
    """Review CR-2, 2026-11-30: key.private.json was ignored only under out/; a run kept under samples/ would have committed it."""
    import subprocess
    lines = _ignore_lines()
    assert "**/key.private.json" in lines and not any(x.rstrip("/").endswith("human") for x in lines)  # src/human/ must ship
    for path in ("samples/s1/human/s1/key.private.json", "human/key.private.json"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0, path
    assert subprocess.run(["git", "check-ignore", "-q", "src/human/score.py"], cwd=ROOT).returncode != 0
