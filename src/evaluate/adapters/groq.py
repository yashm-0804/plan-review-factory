"""The Groq adapter: sends one question (and its picture) to a Groq-hosted model and returns the reply.

What this does: builds an OpenAI-style chat request (the picture goes in as a base64 data URL), calls Groq with the standard library only, and turns HTTP errors into AdapterError. A hard time limit covers the whole call.
What it reads: the key from the GROQ_API_KEY environment variable only; the image bytes and prompt text in the Request.
What it writes: nothing. The key is never stored or put in an error message (key-shaped text is replaced with [hidden]).
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import re
import urllib.error
import urllib.request

from evaluate.adapters.base import Adapter, AdapterError, Reply, Request
from evaluate.adapters.gemini import DEADLINE_S, MAX_EDGE_PX, DeadlinePassed, check_image, within_deadline
from evaluate.util import scrub

KEY_ENV = "GROQ_API_KEY"
KEY_HELP = "GROQ_API_KEY missing or invalid: put it in .env"
URL = "https://api.groq.com/openai/v1/chat/completions"
TIMEOUT_S = 120
MAX_REQUEST_BYTES = 20 * 1024 * 1024  # Groq's documented 20 MB limit for a request with an image (checked 2026-11-30)
SECRET = re.compile(r"gsk_[0-9A-Za-z]{20,}")
# Groq's reasoning_effort for Qwen 3.8: "none" turns reasoning off; "medium" is our "on" (docs/reasoning, checked 2026-11-30).
REASONING = {"off": "none", "on": "medium"}


THINK = re.compile(r"<think>.*?(?:</think>|\Z)", re.DOTALL | re.IGNORECASE)


def final_text(text: str) -> str:
    """The reply without any <think>...</think> block, so only the final ANSWER line can be scored."""
    return THINK.sub("", text).strip()


def redact(text: str) -> str:
    return SECRET.sub("[hidden]", scrub(str(text)))


def _is_daily_limit(message: str) -> bool:
    low = message.lower()
    return "per day" in low or "(rpd)" in low or "(tpd)" in low


def map_http_error(code: int, body: str, retry_after: str | None, model: str) -> AdapterError:
    detail = redact(body)
    try:
        detail = redact(json.loads(body)["error"]["message"])
    except (ValueError, KeyError, TypeError):
        pass
    if code in (401, 403):
        return AdapterError(code, KEY_HELP)
    if code in (413, 429) and "request too large" in detail.lower():
        # one request asks for more tokens than the plan allows per minute (free plan: 1000 output tokens per minute,
        # checked 2026-11-30); waiting cannot fix it, so stop with a setup hint instead of retrying
        return AdapterError(413, f"Groq says the request is too large for {model} on this plan: {detail[:160]}. "
                                 "Lower max_output_tokens for it in config/models.toml.", quota_exhausted=True)
    if code == 429:
        if _is_daily_limit(detail):  # a daily limit: retrying only burns the call budget
            return AdapterError(429, f"Groq daily limit reached for {model}: {detail[:200]}. Try again tomorrow.", quota_exhausted=True)
        try:
            wait = float(retry_after) if retry_after else None
        except ValueError:
            wait = None
        return AdapterError(429, f"Groq rate limit (per minute): {detail[:200]}", retry_after=wait)
    return AdapterError(code, f"Groq error {code}: {detail[:300]}")


class GroqAdapter(Adapter):
    name = "groq"

    def __init__(self, model_id: str, opener=None, deadline_s: float = DEADLINE_S):
        super().__init__(model_id)
        self._open = opener or urllib.request.urlopen
        self.deadline_s = deadline_s

    def build(self, request: Request) -> dict:
        p = request.params
        content: list[dict] = [{"type": "text", "text": request.user_text}]
        if request.image_png_bytes is not None:
            check_image(request.image_png_bytes, int(p.get("max_edge_px", MAX_EDGE_PX)))
            url = "data:image/png;base64," + base64.b64encode(request.image_png_bytes).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": url}})
        body = {"model": self.model_id, "stream": False, "temperature": p.get("temperature", 0),
                "max_completion_tokens": int(p.get("max_output_tokens", 64)),
                "reasoning_effort": REASONING[p.get("thinking", "off")],
                "messages": [{"role": "system", "content": request.system}, {"role": "user", "content": content}]}
        if p.get("thinking", "off") == "on":
            body["reasoning_format"] = "hidden"  # the thinking is not sent back (docs/reasoning, checked 2026-11-30)
        return body

    def _post(self, body: bytes, key: str) -> dict:
        # A plain User-Agent: Groq's front door refuses urllib's default one.
        req = urllib.request.Request(URL, body, {"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                                                 "User-Agent": "plan-review-factory/1.0"})
        try:
            with self._open(req, timeout=TIMEOUT_S) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise map_http_error(e.code, e.read().decode("utf-8", "replace"), e.headers.get("Retry-After") if e.headers else None,
                                 self.model_id) from None
        except urllib.error.URLError as e:
            raise AdapterError(None, f"Groq connection problem: {redact(str(e.reason))[:200]}") from None
        except TimeoutError:
            raise AdapterError(None, f"Groq took longer than {TIMEOUT_S}s") from None
        except (ConnectionError, http.client.HTTPException, json.JSONDecodeError, OSError) as e:
            raise AdapterError(None, f"Groq reply was cut off ({type(e).__name__}); retrying") from None

    def answer(self, request: Request) -> Reply:
        key = os.environ.get(KEY_ENV, "").strip()
        if not key:
            raise AdapterError(401, KEY_HELP)
        body = json.dumps(self.build(request)).encode()
        if len(body) > MAX_REQUEST_BYTES:
            raise AdapterError(400, "Request is over Groq's 20 MB limit; refusing to send it.")
        try:
            data = within_deadline(lambda: self._post(body, key), self.deadline_s)
        except DeadlinePassed:
            raise AdapterError(None, f"Groq gave no reply within {self.deadline_s:.0f}s (the connection stalled); retrying") from None
        choice = (data.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        u = data.get("usage") or {}
        usage = {"in_tokens": int(u.get("prompt_tokens") or 0), "out_tokens": int(u.get("completion_tokens") or 0)}
        reason = str(choice.get("finish_reason") or "stop")
        return Reply(redact(final_text(str(text))), usage, "ok" if reason == "stop" else reason.lower())
