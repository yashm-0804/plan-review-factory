"""What this does: turns the picture into ink, lock-bar and wall masks, learning stroke widths from the image.
What it reads: an RGB array of one plan sheet (1344 x 896).
What it writes: boolean masks only (nothing on disk). Walls are ink that survives an opening as wide as the learned cut."""
import numpy as np
from scipy import ndimage as ndi

PLAN_X1 = 1020  # right panel (legend, rules, title) starts at x 1036; the plan area is left of this
PLAN_Y1 = 790  # the scale bar sits below this line
INK_LUM = 215  # luminance below this is "ink"; light-grey window fill (200) is included so windows read as wall
GREY_LUM = 235  # window fill can be a little lighter than INK_LUM after shrinking
DARK_LUM = 128  # strict black ink, used for the scale bar and for the stroke histogram


def load(path):
    """Load a PNG as an RGB uint8 array."""
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGB"))


def luminance(rgb):
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def red_mask(rgb):
    """Dark-red lock bars: red channel clearly above green and blue."""
    r, g, b = (rgb[..., i].astype(int) for i in range(3))
    return (r - np.maximum(g, b) > 70) & (r > 110)


def learn_cut(ink):
    """Learn the opening size from stroke widths: thin strokes (leaf, arc, text) vs thick (walls).

    Takes the distance transform at the ink skeleton ridge, finds the thin and thick groups and
    returns a cut just above the thin width. Falls back to 4 px if the picture has no clear groups."""
    from skimage.morphology import skeletonize
    sub = ink[:PLAN_Y1, :PLAN_X1]
    dt = ndi.distance_transform_edt(sub)
    ridge = dt[skeletonize(sub)] * 2.0  # local stroke width in px
    thin = ridge[ridge < 3.2]
    thick = ridge[ridge >= 3.2]
    if len(thin) < 50 or len(thick) < 200:
        return 4
    thin_w = np.percentile(thin, 90)
    thick_w = np.percentile(thick, 10)
    return int(max(3, min(round((thin_w + thick_w) / 2 + 0.5), 5)))


def _close1d(mask, k, axis):
    return ndi.minimum_filter1d(ndi.maximum_filter1d(mask, k, axis=axis), k, axis=axis)


def opening(mask, k):
    """Square opening (erode then dilate) with separable filters; keeps strokes at least k px wide."""
    m = ndi.minimum_filter1d(ndi.minimum_filter1d(mask, k, axis=0), k, axis=1)
    return ndi.maximum_filter1d(ndi.maximum_filter1d(m, k, axis=0), k, axis=1)


def wall_mask(rgb):
    """Return (walls, red_bars, cut). Walls include red lock bars (a locked door is wall to a walker)."""
    lum = luminance(rgb)
    dark = lum < DARK_LUM
    # a window is two dark outlines around a light-grey fill: fill grey pixels that sit between dark ones
    between = _close1d(dark, 6, 0) | _close1d(dark, 6, 1)
    ink = (lum < INK_LUM) | ((lum < GREY_LUM) & between)
    ink[:, PLAN_X1:] = False
    ink[PLAN_Y1:, :] = False
    cut = learn_cut(ink)
    walls = opening(ink, cut)
    # drop small blobs (room dots, thick letter bits) so only the building frame remains
    lab, n = ndi.label(walls, structure=np.ones((3, 3)))
    if n:
        sizes = ndi.sum(walls, lab, index=np.arange(1, n + 1))
        keep = np.zeros(n + 1, bool)
        keep[1:] = sizes >= 400
        walls = keep[lab]
    bars = red_mask(rgb)
    bars[:, PLAN_X1:] = False
    bars[PLAN_Y1:, :] = False
    bars = ndi.binary_dilation(bars, iterations=1)
    return walls | bars, bars, cut
