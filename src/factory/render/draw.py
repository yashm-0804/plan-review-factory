"""Low-level drawing: our own world-to-pixel transform and a 2x supersampled canvas.

What this does: converts centimetres to pixels, and draws lines, rectangles, arcs, dots and text at 2x size then shrinks to 1344x896.
What it reads: pixel coordinates at final (1x) size.
What it writes: a Pillow image in memory; save_png writes it with no metadata.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from factory.scene.model import Scene

S = 2  # supersampling factor
W, H = 1344, 896
FONT_PX = 16  # cap height 11 px
HALO_PX = 3
BLACK, WHITE, GREY_FILL, GREY_LINE, RED = (0, 0, 0), (255, 255, 255), (200, 200, 200), (90, 90, 90), (176, 0, 0)
Box = tuple[float, float, float, float]


class Transform:
    """x_px = ox + x_cm * ppm / 100 ; y_px = oy - y_cm * ppm / 100 (y grows upward in the plan, downward on screen)."""

    def __init__(self, scene: Scene) -> None:
        self.ppm = scene.sheet.px_per_m
        self.ox, self.oy = scene.sheet.plan_origin_px

    def pt(self, x_cm: float, y_cm: float) -> tuple[float, float]:
        return (self.ox + x_cm * self.ppm / 100, self.oy - y_cm * self.ppm / 100)

    def length(self, cm: float) -> float:
        return cm * self.ppm / 100


class Canvas:
    def __init__(self) -> None:
        self.img = Image.new("RGB", (W * S, H * S), WHITE)
        self.d = ImageDraw.Draw(self.img)
        self.font = ImageFont.load_default(size=FONT_PX * S)

    def _s(self, *v: float) -> list[float]:
        return [x * S for x in v]

    def line(self, p: tuple[float, float], q: tuple[float, float], width: float, fill=BLACK) -> None:
        self.d.line(self._s(*p, *q), fill=fill, width=round(width * S))

    def rect(self, x0: float, y0: float, x1: float, y1: float, fill=None, outline=None, width: float = 1) -> None:
        self.d.rectangle(self._s(x0, y0, x1, y1), fill=fill, outline=outline, width=round(width * S))

    def arc(self, c: tuple[float, float], r: float, a0: float, a1: float, width: float, fill=BLACK) -> None:
        self.d.arc(self._s(c[0] - r, c[1] - r, c[0] + r, c[1] + r), a0, a1, fill=fill, width=round(width * S))

    def dot(self, c: tuple[float, float], r: float, fill=BLACK) -> None:
        self.d.ellipse(self._s(c[0] - r, c[1] - r, c[0] + r, c[1] + r), fill=fill)

    def polygon(self, pts: list[tuple[float, float]], fill=BLACK) -> None:
        self.d.polygon([v * S for p in pts for v in p], fill=fill)

    def text_size(self, s: str) -> tuple[float, float]:
        x0, y0, x1, y1 = self.d.textbbox((0, 0), s, font=self.font, anchor="ls")
        return ((x1 - x0) / S, (y1 - y0) / S)

    def text_box(self, xy: tuple[float, float], s: str, anchor: str = "mm") -> Box:
        x0, y0, x1, y1 = self.d.textbbox(self._s(*xy), s, font=self.font, anchor=anchor)
        return (x0 / S, y0 / S, x1 / S, y1 / S)

    def text(self, xy: tuple[float, float], s: str, anchor: str = "mm", halo: bool = True) -> Box:
        """Draw text (optionally on a white halo) and return its glyph box at 1x."""
        kw = {"stroke_width": HALO_PX * S, "stroke_fill": WHITE} if halo else {}
        self.d.text(self._s(*xy), s, font=self.font, fill=BLACK, anchor=anchor, **kw)
        x0, y0, x1, y1 = self.d.textbbox(self._s(*xy), s, font=self.font, anchor=anchor)
        return (x0 / S, y0 / S, x1 / S, y1 / S)

    def finish(self) -> Image.Image:
        return self.img.resize((W, H), Image.Resampling.LANCZOS)


def save_png(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")  # no pnginfo is passed, so no text chunks or metadata are written
