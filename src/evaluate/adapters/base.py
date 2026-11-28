"""The adapter interface: one function that turns a request into a reply.

What this does: defines Request, Reply and AdapterError, and the one-method Adapter class every model backend implements.
What it reads: nothing; adapters get a Request and return a Reply (a vendor adapter reads its key from the environment).
What it writes: nothing. A new vendor adapter is about 80 lines: build the vendor's request from Request, call it, map errors to AdapterError.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Request:
    system: str
    user_text: str
    image_png_bytes: bytes | None
    params: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Reply:
    text: str
    usage: dict  # {"in_tokens": int, "out_tokens": int}
    raw_status: str = "ok"  # "ok", or the vendor's stop reason such as "refusal" or "safety"


class AdapterError(Exception):
    """A failed call. status is the HTTP code, or None for a timeout or dropped connection."""

    def __init__(self, status: int | None, message: str, retry_after: float | None = None, quota_exhausted: bool = False):
        super().__init__(message)
        self.quota_exhausted = quota_exhausted  # a daily quota: never retry, and stop the whole run
        self.status = status
        self.retry_after = retry_after


RETRYABLE = {408, 409, 429}


def is_retryable(err: AdapterError) -> bool:
    if err.quota_exhausted:
        return False
    return err.status is None or err.status in RETRYABLE or err.status >= 500


class Adapter:
    name = "base"

    def __init__(self, model_id: str):
        self.model_id = model_id

    def answer(self, request: Request) -> Reply:  # pragma: no cover - interface
        raise NotImplementedError
