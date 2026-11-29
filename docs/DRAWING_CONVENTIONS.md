# Drawing conventions

This file is the **only thing the generator and the independent pixel checker share**. Someone should be able to write a checker from this file alone, without reading generator code. Numbers are in final image pixels (1344 x 896) unless stated. Version 1, 2026-11-22.

## 1. The sheet

- PNG, RGB, 1344 x 896, no metadata. Drawn at 2688 x 1792, then shrunk with LANCZOS, so edges are anti-aliased grey.
- White background, black ink. Plan scale is 20 to 30 px per metre (an integer per plan, the largest that fits the plan area), so 1 m = `px_per_m` px. The scale is only given by the scale bar (section 6); no ratio such as "1:200" is printed.
- North is up. A north arrow with the letter N is printed in the right panel.
- Layout: the building sits in the left area (x from about 72 to 952, y from about 60 to 760; the plan is scaled up to fill it). The right panel (x 1036 to 1324) holds, top to bottom: legend, safety rules box, north arrow, title block. The scale bar sits under the plan (y about 815).

## 2. Label alphabet

| Kind | Format | Meaning |
|---|---|---|
| Room | `R1`, `R2`, ... | A room. Number has no leading zero |
| Corridor | `H1` | The one corridor |
| Door | `D1`, `D2`, ... | Every door, including exit doors |
| Exit | `E1`, `E2`, ... | An exterior door, labelled outside the wall |
| Dimension | `M1`, `M2`, ... | Reserved for dimension lines (later) |
| Safety rule | `FS1` to `FS4` | A rule in the rule box |
| Grid letter | `A B C F G J K` | Grid lines across (later). `D E H M R` are left out because they are label prefixes; `I` and `O` because they look like 1 and 0 |
| Grid number | `1 2 3 4` | Grid lines down (later) |

- **Numbers are random and carry no meaning.** For each plan the numbers 1..n of rooms (and 1..m of doors, 1..k of exits) are handed out by a seeded random shuffle, so a door's number says nothing about which room it serves or where it is. The sets stay contiguous (R1..Rn, D1..Dm, E1..Ek); the corridor is always H1.
- No string fits two kinds. All labels are printed upper case in the sheet's one font at 16 px (capital height 11 px) in black on a white halo (section 5).
- Words and numbers that are **not labels**: legend and title-block text, the scale-bar numbers (`0 5 10 15 20`, then `m`), and the letter `N`. Scale-bar numbers never use 1 to 4 alone, so they cannot be read as grid numbers.
- The label-uniqueness gate (`src/factory/ids.py`, `check_labels`) rejects a sheet if a label is outside the alphabet, if a non-grid label is printed twice, if two label boxes come within 3 px of each other, or if a label runs off the sheet.

## 3. Colours and stroke widths

| Item | Colour (RGB) | Size |
|---|---|---|
| Exterior wall | black (0,0,0) | 7 px thick, drawn on the wall centre line |
| Interior wall | black | 5 px thick |
| Window | fill (200,200,200), outline black 2 px | a band exactly as thick as its wall (7 px, outer walls only); fill is therefore about 3 px |
| Door leaf | black | 2 px line, length = door width |
| Door arc | black | 2 px, a quarter circle, radius = door width |
| Lock bar | dark red (176,0,0) | solid bar across the opening, as thick as the wall (5 px interior); a locked door is drawn as this bar only |
| Room dot | black | filled circle, radius 3 px |
| Text | black | 16 px font |
| Scale bar | black and white segments, black 2 px outline | height 8 px |
| Rule box, legend, title block | black 2 px outline | boxes in the right panel |

Wall ends are square and extend half a thickness past the wall end, so corners are closed. A luminance threshold of about 128 turns walls, door leaves and arcs, lock bars (luminance about 52) and window outlines into ink. A window's light-grey fill is not ink, but its black outline closes it, so a window **reads as wall**: it never opens a gap.

## 4. Doors

- A door is a **gap** in a wall: the wall is cut for the door width (80 to 120 cm, so 16 to 29 px; at the smallest scale an 80 cm opening is 16 px). The opening is the width of the cut.
- The **leaf** is drawn open at 90 degrees: a 2 px line from the hinge end of the opening, perpendicular to the wall, into the space the door swings into. The **arc** is a quarter circle centred on the hinge, running from the leaf tip to the far jamb. The swing side is the side where the leaf and arc are drawn. A leaf and arc touch the opening, never the wall away from it.
- The hinge is at either end of the opening (low or high end along the wall).
- **Locked door:** drawn as the dark red bar **only**: the wall is cut for the opening and the bar fills it, as thick as the wall. **No leaf and no arc are drawn**, so a locked door shows no swing and swing questions are only asked about unlocked doors. To the checker the bar is wall, so it blocks routes. The legend shows the symbol. A locked door has the same label as any other door.
- **Exit door:** an exterior door. The leaf and arc are drawn outside the building (FS1-compliant) unless the sheet is a deliberate FS1 violation, in which case they are drawn inside. Exits are never locked.
- **Door label `D#`:** centred on the opening along the wall, on the side **opposite the swing** (for a locked door, the side opposite its data swing side, which is not visible, so match labels to openings by distance, not by side), with its box 5 px clear of the wall edge. **Exit label `E#`:** centred on the opening, outside the building, 8 px beyond the end of the swing (door width plus 8 px from the wall line).
- Clutter: no furniture or other symbols are drawn within 1.2 door widths of any door. Version 1 draws no furniture at all.

## 5. Labels, dots, halos

- Every label sits on a **white halo**: a white outline of 3 px around the glyphs, painted before the glyphs. The halo may clip nearby ink, so labels are placed at least 5 px from walls, and the generator rejects any sheet where a halo touches a wall, door leaf, arc or lock bar. Each door label is within 50 px of its own opening (exit labels 80 px) and at least 1.25 times closer to it than to any other opening.
- **Room label:** the label `R#` is centred horizontally just above a **black dot** (radius 3 px). The text baseline is 7 px above the dot centre. The dot is the room's reference point (the "dot under the label"); it lies inside the room, at least one door width plus 25 cm from every door of that room.
- **Corridor label:** `H1` is centred (no dot) at the point on the corridor centre line farthest from any corridor door.
- Rule labels `FS1`, `FS2` are printed at the left of the rule box, each followed by its sentence (not a label).

## 6. Scale bar

- Under the plan. Always 20 m long, so 400 to 600 px (never under 300 px). Four 5 m segments, alternating black and white, outlined in black.
- Numbers `0 5 10 15 20` below the ticks and `m` at the right end. Distance in metres = pixels / `px_per_m`, where `px_per_m` = scale-bar length in px / 20.

## 7. Rule box, legend, title block

- **Rule box** ("SAFETY RULES"): lists the rules that apply, each with its ID at the left, followed by its sentence, printed exactly as:
  - FS1: "Every exit door opens in the direction of escape."
  - FS2: "No point is more than 30 m from an exit, walking through door centres (not sprinklered)." or "No point is more than 45 m from an exit, walking through door centres (fully sprinklered building)."
  The text wraps over several lines. The limit changes between sheets, so it must be read from the sheet. A sprinkler pair is the same plan printed with each of the two FS2 sentences; the sheets differ only in the rule box text.
- **Legend:** one row per symbol: wall, window, door with arc, locked door, room dot, and the letters R H D E FS.
- **Title block:** four lines: "GROUND FLOOR PLAN", the occupancy (BUSINESS or MERCANTILE BUILDING), "SHEET nn", "PROJECT nnnn". These are plain text.
- **North arrow:** a filled arrowhead pointing up, with N above it.

## 8. Generator constraints the checker relies on

1. Every exterior door is an exit, with an `E#` label outside. There are **no other gaps** in the exterior wall (windows are not gaps).
2. There is one corridor, `H1`, at least **1.8 m** clear width, measured between wall faces (centre-line width minus one interior wall thickness; the generator uses 2.2 m centre to centre). All spaces are axis-aligned rectangles; every room is convex.
3. Door width is **0.8 to 1.2 m** (exit doors 1.0 to 1.2 m). A door is never closer than 25 cm to the end of its wall or 20 cm to another door.
4. No clutter within 1.2 door widths of any door. Door labels sit at the fixed offset in section 4.
5. A locked door is wall to the checker. Locks are never on exits.
6. **Plans used for FS2 contain no locked doors**, so every travel distance is finite. Plans with locked doors are not used for FS2 questions.
7. Windows are on the north and south exterior walls of rooms only.
8. Every room can reach an exit when nothing is locked. Some rooms are reached only through another room (shop-row suites, two or three door hops from the corridor).

## 9. FS2 and travel distance

**FS2 (simplified from NBC 2016 Part 4, clause 4.4.2.2 and Table 5):** no point in a room is more than the printed limit (30 m, or 45 m when the sheet says fully sprinklered) from an exit.

**Travel distance** is the length of the shortest walking route from a point to the nearest exit door, measured through the centres of the doors on the way, in a straight line between door centres inside each space (rectangles are convex, so straight lines stay inside). The exit door itself ends the route. The most remote point of a room is the room corner or dot farthest by that measure. Locked doors do not exist in FS2 plans. Fair margins: a failing room is at least 15% over the limit and a passing room at least 15% under.

**FS2 precision (how the generator measures it).** Portals are the midpoints of unlocked doors and openings; exit doors count as distance 0. Inside one space the walk between any two portals is a straight line. The most remote point of a room is searched on a 10 cm grid over the room rectangle inset by 4 cm (about half a wall), so the room's own corners count. From a point inside a room the walk goes straight to one of that room's door midpoints, then on through the portal graph. A checker may therefore measure from the room's corners or dot, but a room's answer is its single farthest point.
