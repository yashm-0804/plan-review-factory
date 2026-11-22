"""Draws the whole sheet: plan, legend, scale bar, rule box, title block, north arrow; saves plan.png.

What this does: renders a Scene to a 1344x896 RGB PNG (drawn at 2688x1792 then shrunk with LANCZOS) and lists every label's box.
What it reads: a Scene.
What it writes: an in-memory image and label list; save_png writes plan.png with no metadata.
"""

from __future__ import annotations

from PIL import Image

from factory.render.draw import BLACK, GREY_FILL, RED, Box, Canvas, Transform
from factory.render.plan import EXTERIOR_PX, INTERIOR_PX, draw_plan
from factory.scene.model import Scene

PANEL_X0, PANEL_X1 = 1036, 1324


def _wrap(cv: Canvas, text: str, width: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cv.text_size(trial)[0] <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + [cur]


def draw_scale_bar(cv: Canvas, scene: Scene) -> None:
    sb, ppm = scene.sheet.scale_bar, scene.sheet.px_per_m
    x0, y = sb.pos_px
    seg = sb.length_m * ppm / sb.divisions
    for i in range(sb.divisions):
        cv.rect(x0 + i * seg, y - 4, x0 + (i + 1) * seg, y + 4, fill=BLACK if i % 2 == 0 else (255, 255, 255), outline=BLACK, width=2)
    for i in range(sb.divisions + 1):
        cv.text((x0 + i * seg, y + 18), str(i * sb.length_m // sb.divisions), halo=False)
    cv.text((x0 + sb.divisions * seg + 22, y), "m", halo=False)


def draw_north_arrow(cv: Canvas, x: float, y: float) -> None:
    cv.polygon([(x, y), (x - 10, y + 36), (x, y + 28), (x + 10, y + 36)])
    cv.text((x, y - 12), "N", halo=False)


def draw_legend(cv: Canvas) -> None:
    x0, y0 = PANEL_X0, 20
    cv.rect(x0, y0, PANEL_X1, y0 + 250, outline=BLACK, width=2)
    cv.text((x0 + 12, y0 + 16), "LEGEND", anchor="lm", halo=False)
    rows = ["Wall", "Window", "Door; arc shows swing", "Locked door: red bar", "Dot: room point",
            "R room  H corridor", "D door  E exit  FS rule"]
    for i, label in enumerate(rows):
        y = y0 + 44 + i * 28
        sx = x0 + 12
        if i == 0:
            cv.rect(sx, y - INTERIOR_PX / 2, sx + 44, y + INTERIOR_PX / 2, fill=BLACK)
        elif i == 1:
            cv.rect(sx, y - EXTERIOR_PX / 2, sx + 44, y + EXTERIOR_PX / 2, fill=GREY_FILL, outline=BLACK, width=2)
        elif i == 2:
            cv.line((sx, y + 8), (sx, y - 10), 2)
            cv.arc((sx, y + 8), 18, 270, 360, 2)
        elif i == 3:
            cv.rect(sx, y - INTERIOR_PX / 2, sx + 44, y + INTERIOR_PX / 2, fill=RED)
        elif i == 4:
            cv.dot((sx + 22, y), 3)
        cv.text((x0 + 68, y), label, anchor="lm", halo=False)


def draw_rule_box(cv: Canvas, scene: Scene) -> list[tuple[str, Box]]:
    x0, y0 = PANEL_X0, 284
    labels: list[tuple[str, Box]] = []
    cv.text((x0 + 12, y0 + 16), "SAFETY RULES", anchor="lm", halo=False)
    y = y0 + 44
    for r in scene.rule_box.rules:
        labels.append((r.id, cv.text((x0 + 12, y), r.id, anchor="lm")))
        lines = _wrap(cv, r.text, PANEL_X1 - x0 - 90)
        for j, line in enumerate(lines):
            cv.text((x0 + 70, y + j * 20), line, anchor="lm", halo=False)
        y += len(lines) * 20 + 14
    cv.rect(x0, y0, PANEL_X1, y + 2, outline=BLACK, width=2)
    return labels


def draw_title_block(cv: Canvas, scene: Scene) -> None:
    x0, y0 = PANEL_X0, 716
    cv.rect(x0, y0, PANEL_X1, 876, outline=BLACK, width=2)
    tb = scene.sheet.title_block
    for i, line in enumerate(["GROUND FLOOR PLAN", scene.building.occupancy.upper() + " BUILDING",
                              f"SHEET {tb.sheet_no}", f"PROJECT {tb.project_code}"]):
        cv.text((x0 + 12, y0 + 22 + i * 32), line, anchor="lm", halo=False)


def render_scene(scene: Scene) -> tuple[Image.Image, list[tuple[str, Box]]]:
    cv, tr = Canvas(), Transform(scene)
    labels = draw_plan(cv, tr, scene)
    draw_scale_bar(cv, scene)
    draw_north_arrow(cv, 1090, 650)
    draw_legend(cv)
    labels += draw_rule_box(cv, scene)
    draw_title_block(cv, scene)
    return cv.finish(), labels
