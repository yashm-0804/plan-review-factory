"""The scale bar is measured as one connected shape, so a scanned (slightly tilted) bar keeps its full length (2026-11-30:
the single-row method read a 27 px/m bar as 20 px/m), and the number under its right end is read back."""

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from checker import scale


def bar_sheet(ppm: int, tilt_deg: float = 0.0, end_label: str = "20") -> np.ndarray:
    img = Image.new("RGB", (1344, 896), "white")
    d = ImageDraw.Draw(img)
    x0, y, length = 80, 815, 20 * ppm
    seg = length / 4
    for i in range(4):
        d.rectangle([x0 + i * seg, y - 4, x0 + (i + 1) * seg, y + 4], fill="black" if i % 2 == 0 else "white", outline="black", width=2)
    font = ImageFont.load_default(size=16)
    for i in range(5):
        d.text((x0 + i * seg, y + 18), end_label if i == 4 else str(i * 5), fill="black", anchor="mm", font=font)
    if tilt_deg:
        img = img.rotate(tilt_deg, resample=Image.BICUBIC, center=(x0 + length / 2, y), fillcolor="white")
    return np.asarray(img)


def test_straight_and_tilted_bars_give_the_true_scale():
    for ppm in (20, 26, 30):
        assert scale.read_scale(bar_sheet(ppm))[0] == ppm
        assert scale.read_scale(bar_sheet(ppm, tilt_deg=0.9))[0] == ppm  # scans tilt by up to 1 degree


def test_end_label_is_read():
    rgb = bar_sheet(27)
    assert scale.read_end_label(rgb, scale.read_scale(rgb)[2]) == 20
    rgb = bar_sheet(27, end_label="30")
    assert scale.read_end_label(rgb, scale.read_scale(rgb)[2]) == 30
