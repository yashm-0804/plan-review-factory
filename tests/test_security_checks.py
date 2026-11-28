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


def test_no_env_file_is_not_a_pass(tmp_path, capsys):
    mod = load("security_keyvalues")
    sys.argv = ["x", str(tmp_path / "nope.env")]
    assert mod.main() == 3  # a missing .env is NOT a pass
    assert "NOT RUN" in capsys.readouterr().out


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


def test_dotenv_parsing_and_name_filter(tmp_path):
    mod = load("security_keyvalues")
    env = tmp_path / "e.env"
    env.write_text('OPENAI_API_KEY="aaaaaaaa1111"  # my key\nGW_TOKEN=tttttttt2222 # note\n'
                   'BASE_URL=https://example-host.test/v1\nexport DB_PASSWORD=\'pppppppp3333\'\n')
    assert sorted(mod.read_secrets(env)) == [b"aaaaaaaa1111", b"pppppppp3333", b"tttttttt2222"]


def test_blocked_files_hook_in_temp_repo(tmp_path):
    import shutil
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "security_blocked_files.py", tmp_path / "scripts")
    run = lambda *a: subprocess.run(a, cwd=tmp_path, capture_output=True, text=True)  # noqa: E731
    run("git", "init", "-q")
    hook = ["python3", "scripts/security_blocked_files.py"]
    (tmp_path / "ok.txt").write_text("fine")
    (tmp_path / ".env.example").write_text("KEY=")
    run("git", "add", "-f", "ok.txt", ".env.example")
    assert run(*hook).returncode == 0
    for name, data in [("x.pdf", b"%PDF"), (".env", b"K=1"), ("m.onnx", b"0"), ("big.bin", b"0" * 5_000_001)]:
        (tmp_path / name).write_bytes(data)
        run("git", "add", "-f", name)
        r = run(*hook)
        assert r.returncode == 1 and name in r.stderr, name
        run("git", "rm", "-q", "--cached", "-f", name)
