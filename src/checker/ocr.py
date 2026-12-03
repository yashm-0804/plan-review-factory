"""What this does: reads the printed labels (R1, H1, D12, E1 ...) with RapidOCR and keeps only strings in the label alphabet.
What it reads: the RGB sheet (plan area) or a small up-scaled crop around a spot where a label is missing.
What it writes: a list of Label records (text, centre x, centre y, score). Misreads outside the alphabet are dropped."""
import re
from dataclasses import dataclass

import numpy as np

from .ink import PLAN_X1, PLAN_Y1

# DRAWING_CONVENTIONS section 2: room R, corridor H1, door D, exit E, dimension M, safety rule FS1-FS4
ALPHABET = re.compile(r"^(?:[RDEM][1-9][0-9]{0,2}|H1|FS[1-4])$")
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8", "Z": "2"})
_engine = None


@dataclass
class Label:
    text: str
    cx: float
    cy: float
    score: float


def engine():
    """One shared OCR engine (loading the models takes about a second)."""
    global _engine
    if _engine is None:
        from rapidocr import RapidOCR
        _engine = RapidOCR(params={"Global.log_level": "critical"})
    return _engine


def _lines(rgb):
    """(box, text, score) per OCR line: RapidOCR, or Tesseract only if RapidOCR cannot import or run."""
    try:
        res = engine()(np.ascontiguousarray(rgb))
        return [] if res is None or res.txts is None else list(zip(res.boxes, res.txts, res.scores))
    except Exception as rapid_exc:
        return _tesseract_lines(rgb, rapid_exc)


def _tesseract_lines(rgb, rapid_exc: Exception | None = None):
    """Fallback (PLAN ADR P-3). Needs pytesseract and the tesseract program; otherwise fails clearly,
    naming RapidOCR's own error first, because that is the real cause on a normal install."""
    try:
        import pytesseract
        d = pytesseract.image_to_data(np.ascontiguousarray(rgb), config="--psm 11", output_type=pytesseract.Output.DICT)
    except Exception as exc:
        first = f"RapidOCR failed ({type(rapid_exc).__name__}: {rapid_exc})" if rapid_exc else "RapidOCR failed"
        raise RuntimeError(f"{first}; the Tesseract fallback is unavailable too ({type(exc).__name__}: {exc})") from (rapid_exc or exc)
    out = []
    for t, x, y, w, h, c in zip(d["text"], d["left"], d["top"], d["width"], d["height"], d["conf"]):
        if t.strip():
            out.append((np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], float), t, float(c) / 100))
    return out


def clean(token):
    """Repair look-alike characters in the digit part, then accept only strings in the alphabet."""
    t = token.strip().upper().replace(" ", "").replace(".", "")  # the room dot can read as a full stop
    m = re.match(r"^(FS|[RDEMH])(.+)$", t)
    if not m:
        return None
    t = m.group(1) + m.group(2).translate(_DIGIT_FIX)
    return t if ALPHABET.match(t) else None


def _tokens(text, box):
    """Split one OCR line into whitespace tokens, giving each a share of the box width."""
    xs, ys = box[:, 0], box[:, 1]
    x0, x1, cy = float(xs.min()), float(xs.max()), float(ys.mean())
    parts = text.split()
    total = max(1, sum(len(p) for p in parts) + len(parts) - 1)
    pos = 0
    for p in parts:
        mid = x0 + (x1 - x0) * (pos + len(p) / 2) / total
        yield p, mid, cy
        pos += len(p) + 1


def read(rgb, x0=0, y0=0, scale=1):
    """OCR an image (or a crop that started at x0, y0 and was enlarged by `scale`); return alphabet labels."""
    out = []
    for box, text, score in _lines(rgb):
        for tok, cx, cy in _tokens(text, np.asarray(box, float)):
            t = clean(tok)
            if t:
                out.append(Label(t, x0 + cx / scale, y0 + cy / scale, float(score)))
    return out


def read_plan(rgb, plan_x1=PLAN_X1, plan_y1=PLAN_Y1):
    """First pass: the whole plan area at its native size."""
    return read(rgb[:plan_y1, :plan_x1])


def read_crop(rgb, cx, cy, half=60, halfy=None, prefixes="RDEHM", skip=()):
    """Second pass: crops around (cx, cy), padded with white and enlarged. The detector is touchy about
    scale, so a few enlargements are tried and the first one that yields a wanted label wins."""
    from PIL import Image
    halfy = halfy or half
    h, w = rgb.shape[:2]
    x0, y0 = max(0, int(cx) - half), max(0, int(cy) - halfy)
    x1, y1 = min(w, int(cx) + half), min(h, int(cy) + halfy)
    for scale in (3, 2, 4):
        crop = Image.fromarray(rgb[y0:y1, x0:x1]).resize(((x1 - x0) * scale, (y1 - y0) * scale), Image.LANCZOS)
        pad = 40
        big = np.pad(np.asarray(crop), ((pad, pad), (pad, pad), (0, 0)), constant_values=255)
        found = [lb for lb in read(big, x0 - pad / scale, y0 - pad / scale, scale)
                 if lb.text[0] in prefixes and lb.text not in skip]
        if found:
            return found
    return []
