"""What this does: reads the pixels-per-metre scale from the 20 m scale bar under the plan.
What it reads: the RGB sheet; the bar is the longest horizontal run of black ink between y 790 and 860.
What it writes: a float px_per_m (bar length / 20, rounded because plans use whole pixels per metre) and the bar's x range."""
import re

import numpy as np

from .ink import PLAN_X1, PLAN_Y1

BAR_METRES = 20.0  # DRAWING_CONVENTIONS section 6: the bar is always 20 m long
BAR_Y0, BAR_Y1 = PLAN_Y1, 860


def longest_run(row):
    """Return (start, length) of the longest True run in a 1-D boolean array."""
    padded = np.concatenate(([False], row, [False]))
    d = np.diff(padded.astype(np.int8))
    starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
    if len(starts) == 0:
        return 0, 0
    i = int(np.argmax(ends - starts))
    return int(starts[i]), int(ends[i] - starts[i])


def read_scale(rgb):
    """Return (px_per_m, x_start, x_end) or (None, 0, 0) when no bar is found.
    The bar is the widest connected patch of dark ink in the band under the plan. Measuring the whole patch, not the longest
    dark run in one pixel row, keeps a scanned (slightly tilted) bar in one piece: the single-row method read P0013's 27 px/m
    bar as 20 px/m, which made every FS2 walking distance on scanned sheets 20-35% too long (found 2026-11-30)."""
    from skimage.measure import label, regionprops
    dark = rgb[BAR_Y0:BAR_Y1, :PLAN_X1].sum(axis=2) < 3 * 128
    regions = regionprops(label(dark, connectivity=2))
    if not regions:
        return None, 0, 0
    bar = max(regions, key=lambda r: r.bbox[3] - r.bbox[1])
    x0, x1 = bar.bbox[1], bar.bbox[3]
    if x1 - x0 < 300:
        return None, 0, 0
    # the bar's outline is 2 px wide, so the drawn length is one outline thicker than the bar itself
    ppm = round((x1 - x0 - 2) / BAR_METRES)
    return float(ppm), int(x0), int(x1)


_END = re.compile(r"^[0-9OoIl]{1,3}$")
_FIX = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"})


def read_end_label(rgb, x_end):
    """The number printed under the right end of the scale bar (20 by convention), or None when it can't be read.
    A model reads this number to get the scale, so a sheet whose label disagrees with the 20 m convention must not be
    answered confidently (planted-fault test, 2026-11-30)."""
    from PIL import Image
    from . import ocr
    if not x_end:
        return None
    x0, x1 = max(0, x_end - 45), min(rgb.shape[1], x_end + 18)
    crop = rgb[BAR_Y0:min(rgb.shape[0], BAR_Y1 + 30), x0:x1]
    pad = np.full((crop.shape[0] + 40, crop.shape[1] + 40, 3), 255, dtype=np.uint8)
    pad[20:-20, 20:-20] = crop
    for k in (3, 2, 4):
        big = np.asarray(Image.fromarray(pad).resize((pad.shape[1] * k, pad.shape[0] * k), Image.LANCZOS))
        found = []  # (distance of the text's centre from the bar's end, number)
        for box, text, _ in ocr._lines(big):
            cx = x0 - 20 + float(np.asarray(box, float)[:, 0].mean()) / k
            found += [(abs(cx - x_end), int(t.translate(_FIX))) for t in text.split() if _END.match(t)]
        if found:
            return min(found)[1]
    return None
