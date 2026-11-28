"""Tests for the security scripts and .gitignore: leaks are found without printing them, forbidden files stay out."""

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_no_env_file_skips_cleanly(tmp_path, capsys):
    mod = load("security_keyvalues")
    sys.argv = ["x", str(tmp_path / "nope.env")]
    assert mod.main() == 0
    assert "SKIPPED" in capsys.readouterr().out


def test_leaked_value_is_found_but_never_printed(tmp_path, capsys):
    mod = load("security_keyvalues")
    secret = "plan-review-factory"  # a string that really is inside this repo's files
    env = tmp_path / "fake.env"
    env.write_text(f"API_KEY={secret}\nOTHER=your-key-here\n")
    sys.argv = ["x", str(env)]
    assert mod.main() == 1
    out = capsys.readouterr().out
    assert "found in" in out and secret not in out


def test_placeholders_are_not_searched(tmp_path):
    mod = load("security_keyvalues")
    env = tmp_path / "e.env"
    env.write_text("A=your-key-here\nB=short\nC=\n# D=commentedvalue123\n")
    assert mod.read_secrets(env) == []


def test_gitignore_blocks_secrets_and_licensed_files():
    for path in [".env", ".env.local", "a.pdf", "data/x.csv", "third_party_local/x", "cache/x.json",
                 "m.onnx", "run.log", "out/x"]:
        assert subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", path]).returncode == 0, path
    for path in [".env.example", "samples/cache/x.json"]:
        assert subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", path]).returncode == 1, path


def test_no_forbidden_file_is_tracked():
    files = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True).stdout.split()
    assert not [f for f in files if f.lower().endswith((".pdf", ".onnx", ".log")) or Path(f).name in (".env",)]
