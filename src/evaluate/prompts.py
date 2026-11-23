"""The frozen question prompts, one per condition.

What this does: builds the exact text a model sees for the image, no_image and options_only conditions. Every prompt ends by asking for one line, ANSWER: <letter>.
What it reads: one question item (question text and lettered options). It never reads the explanation or the answer.
What it writes: nothing. Changing any wording here must change PROMPT_VERSION (in __init__.py); a test fails if the text changes without it.
"""

from __future__ import annotations

from evaluate import PROMPT_VERSION
from evaluate.adapters.base import Request

SYSTEM = (
    "You are checking a commercial floor plan the way a plan reviewer would. "
    "Answer the multiple-choice question using only what is given."
)
FORMAT_LINE = "Reply with exactly one line in this form: ANSWER: <letter>"
CONDITIONS = ("image", "no_image", "options_only", "wrong_image")
IMPLEMENTED = ("image", "no_image", "options_only")  # wrong_image arrives with AI-3


def format_option(value) -> str:
    return ", ".join(value) if isinstance(value, list) else str(value)


def options_block(item: dict) -> str:
    return "\n".join(f"{o['letter']}. {format_option(o['value'])}" for o in item["options"])


def user_text(item: dict, condition: str) -> str:
    opts = options_block(item)
    if condition in ("image", "wrong_image"):
        return f"The image is a floor plan sheet.\n\nQuestion: {item['question']}\n\nOptions:\n{opts}\n\n{FORMAT_LINE}"
    if condition == "no_image":
        return f"No image is provided.\n\nQuestion: {item['question']}\n\nOptions:\n{opts}\n\n{FORMAT_LINE}"
    if condition == "options_only":
        return f"Pick the most likely answer.\n\nOptions:\n{opts}\n\n{FORMAT_LINE}"
    raise ValueError(f"unknown condition: {condition}")


def uses_image(condition: str) -> bool:
    return condition in ("image", "wrong_image")


def build_request(item: dict, condition: str, image_png_bytes: bytes | None, params: dict) -> Request:
    """wrong_image hook: AI-3 passes another plan's PNG here; the text is the same as the image condition."""
    if uses_image(condition) and image_png_bytes is None:
        raise ValueError(f"{condition} needs image bytes")
    return Request(SYSTEM, user_text(item, condition), image_png_bytes if uses_image(condition) else None, dict(params))


__all__ = ["PROMPT_VERSION", "CONDITIONS", "IMPLEMENTED", "build_request", "user_text"]
