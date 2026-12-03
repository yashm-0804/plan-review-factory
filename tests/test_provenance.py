"""Tests for the provenance manifest: clean runs verify, tampered runs fail."""


from PIL import Image

from factory.provenance import main, verify_manifest, write_manifest


def make_run(tmp_path):
    run = tmp_path / "run"
    (run / "plans" / "p1").mkdir(parents=True)
    (run / "plans" / "p1" / "scene.json").write_text('{"a": 1}\n')
    Image.new("RGB", (8, 8), (255, 255, 255)).save(run / "plans" / "p1" / "plan.png")
    return run


def test_clean_run_verifies_and_manifest_is_repeatable(tmp_path):
    run = make_run(tmp_path)
    a = write_manifest(run).read_text()
    b = write_manifest(run).read_text()
    assert a == b
    assert verify_manifest(run) == []
    assert main(["verify", "--run-dir", str(run)]) == 0


def test_tampered_item_file_fails(tmp_path):
    run = make_run(tmp_path)
    write_manifest(run)
    (run / "plans" / "p1" / "scene.json").write_text('{"a": 2}\n')
    assert verify_manifest(run) == ["CHANGED  plans/p1/scene.json"]
    assert main(["verify", "--run-dir", str(run)]) == 1


def test_tampered_png_fails(tmp_path):
    run = make_run(tmp_path)
    write_manifest(run)
    im = Image.open(run / "plans" / "p1" / "plan.png").convert("RGB")
    im.putpixel((3, 3), (0, 0, 0))
    im.save(run / "plans" / "p1" / "plan.png")
    assert verify_manifest(run) == ["CHANGED  plans/p1/plan.png"]


def test_png_reencoding_is_not_tampering(tmp_path):
    run = make_run(tmp_path)
    write_manifest(run)
    p = run / "plans" / "p1" / "plan.png"
    Image.open(p).save(p, optimize=True, compress_level=9)
    assert verify_manifest(run) == []


def test_missing_and_extra_files_and_lock_change(tmp_path):
    run = make_run(tmp_path)
    lock = tmp_path / "uv.lock"
    lock.write_text("one")
    write_manifest(run, lock_path=lock)
    (run / "new.txt").write_text("x")
    (run / "plans" / "p1" / "scene.json").unlink()
    lock.write_text("two")
    problems = verify_manifest(run, lock_path=lock)
    assert "EXTRA    new.txt" in problems and "MISSING  plans/p1/scene.json" in problems
    assert "CHANGED  uv_lock_sha256" in problems


def test_no_manifest_fails(tmp_path):
    assert main(["verify", "--run-dir", str(tmp_path)]) == 1


def test_bare_verify_checks_recorded_config(tmp_path, monkeypatch):
    run = make_run(tmp_path)
    cfg = tmp_path / "cfg.toml"
    cfg.write_text("seed = 1")
    write_manifest(run, config_path=cfg)
    assert verify_manifest(run) == []
    cfg.write_text("seed = 2")
    assert verify_manifest(run) == ["CHANGED  config_sha256"]
    assert main(["verify", "--run-dir", str(run)]) == 1


def test_bare_verify_uses_cwd_uv_lock(tmp_path, monkeypatch):
    run = make_run(tmp_path)
    (tmp_path / "uv.lock").write_text("a")
    monkeypatch.chdir(tmp_path)
    write_manifest(run, lock_path=tmp_path / "uv.lock")
    assert verify_manifest(run) == []
    (tmp_path / "uv.lock").write_text("b")
    assert verify_manifest(run) == ["CHANGED  uv_lock_sha256"]


def test_corrupt_png_reports_changed_not_traceback(tmp_path):
    run = make_run(tmp_path)
    write_manifest(run)
    (run / "plans" / "p1" / "plan.png").write_bytes(b"not a png")
    assert verify_manifest(run) == ["CHANGED  plans/p1/plan.png"]


def test_a_nested_file_named_manifest_json_is_still_checked(tmp_path):
    """Review F3: only the run's own top-level manifest.json is left out of the manifest."""
    from factory.provenance import build_manifest

    run = tmp_path / "s1-abc"
    (run / "report").mkdir(parents=True)
    (run / "report" / "manifest.json").write_text('{"a": 1}')
    (run / "manifest.json").write_text("{}")
    files = build_manifest(run)["files"]
    assert "report/manifest.json" in files and "manifest.json" not in files
