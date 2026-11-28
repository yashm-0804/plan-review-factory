"""The scene model: everything about one plan, in integer centimetres.

What this does: defines the data classes (rooms, walls, doors, windows, rule box, sheet, derived facts) for one plan.
What it reads: nothing by itself; the layout generator fills it in and geometry/graph.py fills in `derived`.
What it writes: scene.json (through jsonio) when the pipeline saves it.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

Pt = tuple[int, int]
SCHEMA_VERSION = 1
GENERATOR_VERSION = "0.1.0"
OUTSIDE = "OUTSIDE"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rect(_M):
    """Axis-aligned rectangle; x to the east, y to the north, origin at the building's south-west corner."""

    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def cx(self) -> int:
        return (self.x0 + self.x1) // 2

    @property
    def cy(self) -> int:
        return (self.y0 + self.y1) // 2


class Plan(_M):
    plan_id: str
    schema_version: int = SCHEMA_VERSION
    run_seed: int
    plan_seed: int
    generator_version: str = GENERATOR_VERSION
    archetype: Literal["office", "shop"]
    remote_room: str | None = None  # the remote_room target kind (pair, fail, far45), or None for an ordinary plan
    variant_of: str | None = None
    variant_change: dict[str, object] | None = None


class ScaleBar(_M):
    length_m: int
    divisions: int
    pos_px: Pt  # left end, vertical centre of the bar


class TitleBlock(_M):
    sheet_no: str
    project_code: str


class Sheet(_M):
    width_px: int = 1344
    height_px: int = 896
    px_per_m: int
    plan_origin_px: Pt  # pixel of the building's south-west corner (0, 0)
    north_deg: int = 0
    scale_bar: ScaleBar
    title_block: TitleBlock
    condition: Literal["clean", "scanned"] = "clean"
    clutter: int = 0
    scan_strength: float = 0.0  # degrade strength used when condition is "scanned"


class Building(_M):
    occupancy: Literal["Business", "Mercantile"]
    sprinklered: bool
    footprint_cm: Rect


class Space(_M):
    id: str  # R1... for rooms, H1 for the corridor
    kind: Literal["room", "corridor"]
    rect_cm: Rect  # wall centre lines
    label_pt_cm: Pt  # where the label dot goes
    use: Literal["office", "shop", "store", "corridor"]
    has_window: bool = False


class Wall(_M):
    id: str
    a_cm: Pt
    b_cm: Pt
    kind: Literal["exterior", "interior"]
    spaces: list[str]  # the one or two spaces it separates


class Door(_M):
    id: str
    wall_id: str
    between: list[str]  # [space, space] or [space, OUTSIDE]
    center_cm: Pt
    width_cm: int  # 80 to 120
    hinge: Literal["low", "high"]  # end of the opening with the hinge, along the wall
    swings_into: str  # a space id or OUTSIDE
    locked: bool = False
    is_exit: bool = False
    exit_id: str | None = None
    kind: Literal["door", "opening"] = "door"


class Window(_M):
    id: str
    wall_id: str
    center_cm: Pt
    width_cm: int


class Grid(_M):
    x_lines: list[dict[str, object]] = []
    y_lines: list[dict[str, object]] = []
    columns: list[dict[str, object]] = []


class Dimension(_M):
    id: str
    a_cm: Pt
    b_cm: Pt
    offset_cm: int
    true_len_cm: int
    printed_m: str
    faulty: bool = False
    error_pct: int = 0


class RuleItem(_M):
    id: str
    text: str
    limit_m: int | None = None


class RuleBox(_M):
    rules: list[RuleItem]
    fs2_limit_m: int  # 30, or 45 with the sprinkler note
    sprinkler_note: bool


class Derived(_M):
    """Written by geometry/graph.py, never by the renderer."""

    reachable: dict[str, bool] = {}
    trapped: list[str] = []
    critical_doors: list[str] = []
    door_exit_dist_m: dict[str, float] = {}  # GEN-4
    room_max_travel_m: dict[str, float] = {}  # GEN-4
    remote_pt_cm: dict[str, Pt] = {}  # GEN-4


class Scene(_M):
    plan: Plan
    sheet: Sheet
    building: Building
    spaces: list[Space]
    walls: list[Wall]
    doors: list[Door]
    windows: list[Window] = []
    grid: Grid = Grid()
    dimensions: list[Dimension] = []
    rule_box: RuleBox
    derived: Derived = Derived()

    def space(self, sid: str) -> Space:
        return next(s for s in self.spaces if s.id == sid)

    def wall(self, wid: str) -> Wall:
        return next(w for w in self.walls if w.id == wid)

    @property
    def rooms(self) -> list[Space]:
        return [s for s in self.spaces if s.kind == "room"]
