"""The lock-guess baseline: a shortcut that answers "who is trapped" without following any route.

What this does: guesses that a room is trapped exactly when every door of that room is drawn locked (perfect door reading, no graph search).
What it reads: a Scene, optionally with some doors' locked flags overridden.
What it writes: nothing; it returns the guessed answer, and scores the guess against the real answers.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from factory.ids import natural_key
from factory.questions.candidate import ALL_CLEAR
from factory.scene.model import Scene



def lock_guess(scene: Scene, locked: dict[str, bool] | None = None) -> list[str]:
    """Rooms whose own doors are all locked. `locked` overrides door flags (door id -> locked)."""
    def is_locked(d) -> bool:  # noqa: ANN001
        return locked.get(d.id, d.locked) if locked else d.locked

    out = []
    for r in scene.rooms:
        own = [d for d in scene.doors if r.id in d.between]
        if own and all(is_locked(d) for d in own):
            out.append(r.id)
    return sorted(out, key=natural_key)


def guess_value(scene: Scene, locked: dict[str, bool] | None = None) -> list[str] | str:
    g = lock_guess(scene, locked)
    return g if g else ALL_CLEAR


def accuracy(rows: Iterable[tuple[Any, Any]]) -> dict[str, Any]:
    """rows are (guessed value, true answer value) pairs; returns n, correct and the share correct."""
    rows = list(rows)
    ok = sum(1 for g, a in rows if g == a)
    return {"n": len(rows), "correct": ok, "accuracy": round(ok / len(rows), 4) if rows else None}
