"""Seeds: one reproducible random stream per plan, and the run ID.

What this does: turns a run seed and a plan number into a random generator, and names a run from its seed and its settings.
What it reads: the run seed, the plan number, and the settings dictionary.
What it writes: nothing. It never uses hash() (which changes between runs) and never reads the clock.
"""

from __future__ import annotations

import hashlib
import random
from typing import Any

from factory import jsonio


def plan_rng(run_seed: int, index: int) -> random.Random:
    """The random stream for plan number `index` (a string seed is hashed with SHA-512, so it is stable)."""
    return random.Random(f"{run_seed}:{index}")


def plan_seed_int(run_seed: int, index: int) -> int:
    """A small integer recorded in scene.json so a plan can be traced to its stream."""
    return int(hashlib.sha256(f"{run_seed}:{index}".encode()).hexdigest()[:8], 16)


def config_sha8(config: dict[str, Any]) -> str:
    return hashlib.sha256(jsonio.dumps(config).encode()).hexdigest()[:8]


def run_id(run_seed: int, config: dict[str, Any]) -> str:
    return f"s{run_seed}-{config_sha8(config)}"
