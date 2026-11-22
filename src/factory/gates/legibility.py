"""The basic legibility record: are the drawn features big enough to read?

What this does: measures text height, door opening size, wall thickness and scale-bar length in final pixels, and says pass or fail.
What it reads: a Scene and the label boxes the renderer returned.
What it writes: nothing; it returns a dictionary that the pipeline saves as legibility.json.
"""

from __future__ import annotations

from typing import Any

from factory.render.draw import FONT_PX
from factory.render.plan import EXTERIOR_PX, INTERIOR_PX, LEAF_PX
from factory.scene.model import Scene

MIN_DOOR_PX, MIN_CAP_PX, MIN_SCALE_PX = 16.0, 11.0, 300.0


def legibility(scene: Scene, labels: list[tuple[str, tuple[float, float, float, float]]]) -> dict[str, Any]:
    ppm = scene.sheet.px_per_m
    caps = [b[3] - b[1] for t, b in labels if t.startswith("R")]  # room labels are all capitals/digits at the label size
    rec: dict[str, Any] = {
        "min_label_cap_px": round(min(caps), 2) if caps else None,
        "font_px": FONT_PX,
        "min_door_opening_px": round(min(d.width_cm for d in scene.doors) * ppm / 100, 2),
        "scale_bar_px": scene.sheet.scale_bar.length_m * ppm,
        "interior_wall_px": INTERIOR_PX, "exterior_wall_px": EXTERIOR_PX, "leaf_arc_px": LEAF_PX,
        "px_per_m": ppm, "label_count": len(labels),
    }
    rec["passes"] = bool(
        rec["min_door_opening_px"] >= MIN_DOOR_PX and rec["scale_bar_px"] >= MIN_SCALE_PX
        and (rec["min_label_cap_px"] or MIN_CAP_PX) >= MIN_CAP_PX - 0.5)
    return rec
