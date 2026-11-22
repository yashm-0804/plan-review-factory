"""The settings for one run, read from a TOML file.

What this does: reads config/default.toml (counts, archetype mix, dials) and checks every value.
What it reads: a .toml file, using the standard-library tomllib.
What it writes: nothing; it returns a validated settings object.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Dials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    px_per_m: tuple[int, int] = (20, 30)  # the plan is drawn at the largest scale that fits; at 20 px/m an 0.8 m door is 16 px
    corridor_width_cm: int = Field(220, ge=200)  # centre-line width; clear width is about 20 cm less
    room_width_cm: tuple[int, int] = (400, 650)
    building_width_cm: tuple[int, int] = (2400, 4400)
    south_depth_cm: tuple[int, int] = (500, 600)
    north_depth_cm: int = 1200
    suite_prob: float = 0.6  # shop row: share of north columns that are suites
    deep_suite_prob: float = 0.4  # chance a suite has a third room (three hops)
    two_exit_prob: float = 0.7
    link_door_prob: float = 0.25  # a second door between neighbouring rooms (makes loops)
    lock_plan_prob: float = 0.6  # share of plans that draw any locked door (the rest suit FS2)
    max_locks: int = Field(2, ge=1)
    sprinkler_prob: float = 0.4
    window_prob: float = 0.85
    bad_exit_swing_prob: float = 0.0  # exit door swings inward (an FS1 violation); off by default


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: int = 7
    count: int = Field(24, ge=1)
    max_attempts: int = Field(40, ge=1)
    archetype_mix: dict[str, float] = {"office": 0.5, "shop": 0.5}
    dials: Dials = Dials()


def load_config(path: Path) -> Config:
    with open(path, "rb") as f:
        raw: dict[str, Any] = tomllib.load(f)
    return Config.model_validate(raw)
