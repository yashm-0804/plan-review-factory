"""What this does: reads the FS2 distance limit ("30 m" or "45 m") printed in the safety rules box.
What it reads: the right-hand panel of the RGB sheet, through the shared OCR engine (rule text is not a label).
What it writes: the limit in metres, or None when the sheet shows no limit or two different ones."""
import re

from . import ocr
from .ink import PLAN_X1

LIMITS = (30, 45)  # DRAWING_CONVENTIONS section 7: the only two limits a sheet prints
_NUM = re.compile(r"\b([0-9OoIl]{2})\s*m\b")
_FIX = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"})


def read_limit(rgb):
    """The FS2 limit in metres from the rule box text, or None."""
    panel = rgb[:, PLAN_X1:]
    found = set()
    for _, text, _ in ocr._lines(panel):
        for m in _NUM.finditer(text):
            n = int(m.group(1).translate(_FIX))
            if n in LIMITS:
                found.add(n)
    return found.pop() if len(found) == 1 else None
