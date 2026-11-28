"""The scanned look: same size, byte-identical for one seed, different for another, small and bounded."""

import numpy as np
import pytest
from PIL import Image

from factory.render.degrade import degrade, save_degraded


@pytest.fixture(scope="module")
def sheet():
    img = Image.new("RGB", (1344, 896), "white")
    a = np.asarray(img).copy()
    a[300:306, 100:900] = 0  # a wall-like black bar
    return Image.fromarray(a)


def test_size_mode_and_determinism(sheet):
    a, b = degrade(sheet, 11, 1.0), degrade(sheet, 11, 1.0)
    assert a.size == (1344, 896) and a.mode == "RGB"
    assert a.tobytes() == b.tobytes()
    assert degrade(sheet, 12, 1.0).tobytes() != a.tobytes()


def test_strength_scales_the_damage(sheet):
    src = np.asarray(sheet, dtype=int)
    d = [np.abs(np.asarray(degrade(sheet, 3, s), dtype=int) - src).mean() for s in (0.5, 1.0)]
    assert 0 < d[0] < d[1] < 20
    assert degrade(sheet, 3, 0.0).tobytes() == sheet.tobytes()


def test_noise_level_and_white_corner(sheet):
    out = np.asarray(degrade(sheet, 5, 1.0), dtype=float)
    assert 3.0 < out[600:700, 1000:1100].std() < 9.0  # blank paper carries grain of about 8 grey levels (clipped at white)
    assert out[0:20, 0:20].mean() > 235


def test_saved_png_has_no_metadata_and_bad_input_fails(sheet, tmp_path):
    save_degraded(sheet, tmp_path / "s.png", 1, 0.5)
    im = Image.open(tmp_path / "s.png")
    assert im.size == (1344, 896) and not im.info
    with pytest.raises(ValueError):
        degrade(Image.new("RGB", (100, 100)), 1)
    with pytest.raises(ValueError):
        degrade(sheet, 1, 1.5)
