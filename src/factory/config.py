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
    remote_room_prob: float = Field(0.0, ge=0, le=1)  # share of plans built with one far suite and no locks (FS2 plans)
    remote_kinds: dict[str, float] = {"pair": 0.5, "fail": 0.35, "far45": 0.15}  # pair: far room 34.5-38.25 m; fail: 34.5 m or more at 30 m; far45: 51.75 m or more at 45 m
    fs1_plan_prob: float = Field(0.0, ge=0, le=1)  # share of ordinary (not remote_room) plans drawn lock-free with every exit swinging outward: each gets an FS1 swing-flip twin, so the lock plans can stay at lock_plan_prob
    scanned_fraction: float = Field(0.0, ge=0, le=1)  # share of plans drawn as a scan
    scanned_strength: float = Field(0.3, ge=0, le=1)  # degrade strength for a scan (0.3: the checker stays right or unsure)


class QuestionDials(BaseModel):
    """Settings for the question builder and the gates (the [questions] table of config/default.toml)."""

    model_config = ConfigDict(extra="forbid")
    lock_mix: dict[str, float] = {"harmless": 0.1, "simple": 0.1, "hard": 0.8}  # what a locked plan's locks do (see questions/locks.py)
    decoy_prob: float = Field(1.0, ge=0, le=1)  # chance a trap plan also draws locks that trap nobody
    decoy_max: int = Field(4, ge=1)  # most such decoy locks on one plan
    second_cluster_prob: float = Field(0.5, ge=0, le=1)  # hard plans: chance of a second, separate trap
    max_cut: int = Field(3, ge=1)  # most locks used to trap one group of rooms
    pair_prob: float = Field(0.4, ge=0, le=1)  # share of eligible plans that also get a "-v1" minimal-pair plan
    f1_connects_per_plan: int = Field(2, ge=0)
    f1_swing_per_plan: int = Field(1, ge=0)
    wayout_candidates_per_plan: int = Field(8, ge=0)
    way_out_per_plan: int = Field(2, ge=1)  # most f2_way_out questions kept per plan (after the gates), so they do not crowd out the other types
    wayout_margin: float = Field(0.15, ge=0)  # the second-best door's route must be this much longer
    letter_tolerance: float = 0.10  # an answer letter's share may differ this much from 1 / option count (groups of 12 or more)
    fs1_pair_prob: float = Field(0.5, ge=0, le=1)  # share of eligible lock-free plans that get an FS1 swing-flip twin
    shortcut_margin: float = 0.15  # an answer-blind heuristic may beat chance by at most this much (gates/shortcuts.py)


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: int = 7
    count: int = Field(24, ge=1)
    max_attempts: int = Field(40, ge=1)
    archetype_mix: dict[str, float] = {"office": 0.5, "shop": 0.5}
    dials: Dials = Dials()
    questions: QuestionDials = QuestionDials()


def load_config(path: Path) -> Config:
    with open(path, "rb") as f:
        raw: dict[str, Any] = tomllib.load(f)
    return Config.model_validate(raw)
