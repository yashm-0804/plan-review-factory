"""What this does: runs the whole pixel pipeline once per image and matches labels to rooms and door openings.
What it reads: one plan PNG. Pipeline: ink, walls, scale bar, gaps and regions, OCR, label matching.
What it writes: an in-memory Analysis used by families.py; results are cached per image path."""
import os

import numpy as np
from scipy import ndimage as ndi

from . import ink, ocr, regions, scale

DOOR_RATIO = 1.25  # a door label must be this much closer to its own opening than to any other
MAX_DOOR_LABEL_PX = 70  # DRAWING_CONVENTIONS: a door label is within 50 px of its opening
MIN_ROOM_PX = 800  # a region smaller than this is not a room
_cache = {}


class Analysis:
    def __init__(self, path):
        self.rgb = ink.load(path)
        self.ppm, _, self.bar_x1 = scale.read_scale(self.rgb)
        walls, bars, _ = ink.wall_mask(self.rgb)
        self.geo = regions.build(walls, bars, self.ppm or 24.0) if self.ppm else None
        self.labels = ocr.read_plan(self.rgb) if self.geo else []
        self.retried = set()
        self._fill_missing_doors()
        self.unnamed = self._fill_missing_rooms()

    # ---- labels -------------------------------------------------------------------------------
    def of_kind(self, prefix):
        """Labels starting with `prefix`; a text printed twice is dropped (labels are unique)."""
        seen, dup = {}, set()
        for lb in self.labels:
            if lb.text.startswith(prefix) and not lb.text.startswith("FS"):
                if lb.text in seen:
                    dup.add(lb.text)
                seen[lb.text] = lb
        return {k: v for k, v in seen.items() if k not in dup}, dup

    def door_match(self):
        """For each D label, its nearest opening, second-nearest distance ratio; returns a list of dicts."""
        ops = self.geo.openings
        out = []
        for text, lb in self.of_kind("D")[0].items():
            d = sorted((np.hypot(o.cx - lb.cx, o.cy - lb.cy), i) for i, o in enumerate(ops))
            if not d:
                continue
            d1, i1 = d[0]
            d2, i2 = d[1] if len(d) > 1 else (1e9, -1)
            ok = d1 <= MAX_DOOR_LABEL_PX and d2 >= DOOR_RATIO * d1
            out.append({"text": text, "op": i1, "second": i2, "ok": ok, "d1": d1})
        return out

    def _fill_missing_doors(self):
        """Second OCR pass: enlarge a crop around every opening that no door label claimed yet."""
        if not self.geo:
            return
        claimed = {m["op"] for m in self.door_match() if m["ok"]}
        have = {lb.text for lb in self.labels}
        for i, o in enumerate(self.geo.openings):
            if i in claimed:
                continue
            for lb in ocr.read_crop(self.rgb, o.cx, o.cy, half=75, prefixes="D", skip=have):
                self.labels.append(lb)
                have.add(lb.text)

    def unnamed_regions(self):
        """Ids of non-OUTSIDE regions big enough to be a room that hold no R or H label centre."""
        named = {regions.region_at(self.geo, lb.cx, lb.cy) for lb in self.labels if lb.text[0] in "RH"}
        ids, counts = np.unique(self.geo.regions[self.geo.regions > 0], return_counts=True)
        return [int(i) for i, c in zip(ids, counts) if c >= MIN_ROOM_PX and i != self.geo.outside and i not in named]

    def _fill_missing_rooms(self):
        """Second OCR pass over every room-sized region that has no label yet; returns those still unnamed."""
        if not self.geo:
            return []
        for rid in self.unnamed_regions():
            self.retry_room(rid)
        return self.unnamed_regions()

    def label_region(self, text):
        """Region id under a room/corridor label, or None when the label was not read (or read twice)."""
        found, dup = self.of_kind(text[0])
        lb = found.get(text)
        if lb is None:
            return None
        rid = regions.region_at(self.geo, lb.cx, lb.cy)
        return rid or None

    def retry_room(self, rid):
        """Second pass for one region with no room label: find its dot and read the text just above it."""
        if rid in self.retried:
            return
        self.retried.add(rid)
        have = {lb.text for lb in self.labels}
        for dx, dy in self._dots_in(rid):
            found = ocr.read_crop(self.rgb, dx, dy - 14, half=40, halfy=26, prefixes="RH", skip=have)
            if found:
                self.labels.append(found[0])
                return

    def _dots_in(self, rid):
        """Centres of small round black blobs (room dots) that lie inside region `rid`."""
        dark = ink.luminance(self.rgb) < 128
        lab, n = ndi.label(dark & (ndi.binary_dilation(self.geo.regions == rid, iterations=2)))
        out = []
        for i, sl in enumerate(ndi.find_objects(lab), 1):
            hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
            area = int((lab[sl] == i).sum())
            if 5 <= hh <= 9 and 5 <= ww <= 9 and area >= 0.6 * hh * ww:
                out.append(((sl[1].start + sl[1].stop) / 2, (sl[0].start + sl[0].stop) / 2))
        return out


def get(path):
    """Analyse an image once and reuse the result while the file is unchanged (path, mtime, size)."""
    st = os.stat(path)
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key not in _cache:
        _cache[key] = Analysis(path)
    return _cache[key]
