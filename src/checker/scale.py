"""What this does: reads the pixels-per-metre scale from the 20 m scale bar under the plan.
What it reads: the RGB sheet; the bar is the longest horizontal run of black ink between y 790 and 860.
What it writes: a float px_per_m (bar length / 20, rounded because plans use whole pixels per metre) and the bar's x range."""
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
    """Return (px_per_m, x_start, x_end) or (None, 0, 0) when no bar is found."""
    dark = rgb[BAR_Y0:BAR_Y1, :PLAN_X1].sum(axis=2) < 3 * 128
    best = (0, 0)
    for row in dark:
        s, n = longest_run(row)
        if n > best[1]:
            best = (s, n)
    if best[1] < 300:
        return None, 0, 0
    # the bar's outline is 2 px wide, so the drawn length is one outline thicker than the bar itself
    ppm = round((best[1] - 2) / BAR_METRES)
    return float(ppm), best[0], best[0] + best[1]
