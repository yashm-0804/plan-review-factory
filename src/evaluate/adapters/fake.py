"""The fake model: a stand-in that answers from a hash of the request.

What this does: gives the same reply for the same request every time, so tests and demos are stable; it can also simulate errors and refusals.
What it reads: the request only. No network and no key.
What it writes: nothing. MOCK: this stands in for a real model; its accuracy means nothing.
"""

from __future__ import annotations

import hashlib

from evaluate.adapters.base import Adapter, AdapterError, Reply, Request


class FakeAdapter(Adapter):
    # MOCK: stands in for a real vendor model; answers come from a hash, not from reading the image.
    name = "fake"

    def __init__(self, model_id: str, script: list | None = None):
        super().__init__(model_id)
        # script: statuses to raise before answering, one per call, e.g. [429, 429, None] (None = answer).
        self.script = list(script or [])
        self.calls = 0

    def answer(self, request: Request) -> Reply:
        self.calls += 1
        if self.script:
            step = self.script.pop(0)
            if step is not None:
                raise AdapterError(step, f"simulated error {step}", retry_after=0.0 if step == 429 else None)
        h = hashlib.sha256()
        for part in (self.model_id, request.system, request.user_text):
            h.update(part.encode("utf-8"))
        h.update(request.image_png_bytes or b"")
        d = h.digest()
        n_in = (len(request.system) + len(request.user_text)) // 4 + (1536 if request.image_png_bytes else 0)
        if "[[fake:refuse]]" in request.user_text:
            return Reply("I'm sorry, I can't help with that.", {"in_tokens": n_in, "out_tokens": 9}, "refusal")
        letter = "ABCD"[d[0] % 4]
        style = d[1] % 16
        if style == 0:
            text = f"I think the answer is {letter}."  # fallback-style reply
        elif style == 1:
            text = "Hard to say from this."  # unparseable reply
        else:
            text = f"ANSWER: {letter}"
        return Reply(text, {"in_tokens": n_in, "out_tokens": len(text) // 4 + 1}, "ok")
