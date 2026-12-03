"""When OCR cannot run, the error must name the real cause (RapidOCR) first, not only the Tesseract fallback (review F9)."""

import sys

import numpy as np
import pytest

from checker import ocr


def test_rapidocr_failure_is_named_when_the_fallback_is_missing_too(monkeypatch):
    def broken_engine():
        raise ValueError("onnx model file missing")

    monkeypatch.setattr(ocr, "engine", broken_engine)
    monkeypatch.setitem(sys.modules, "pytesseract", None)  # makes `import pytesseract` raise ImportError
    with pytest.raises(RuntimeError) as ei:
        ocr._lines(np.zeros((8, 8, 3), np.uint8))
    msg = str(ei.value)
    assert msg.startswith("RapidOCR failed")
    assert "onnx model file missing" in msg  # the real cause is kept
    assert "Tesseract" in msg  # and the fallback's failure is still reported
    assert isinstance(ei.value.__cause__, ValueError)  # the traceback points at RapidOCR
