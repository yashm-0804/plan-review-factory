"""The Google Gemini adapter: sends one question (and its picture) to Gemini and returns the reply.

What this does: builds the Gemini request from a Request, refuses images that might be resized silently, calls the API, and turns SDK errors into AdapterError.
What it reads: the key from the GEMINI_API_KEY environment variable only; the image bytes and prompt text in the Request.
What it writes: nothing. The key is never stored or put in an error message (any key-shaped text is replaced with [hidden]).
"""

from __future__ import annotations

import io
import os
import re
import sys
import threading

from PIL import Image

from evaluate.adapters.base import Adapter, AdapterError, Reply, Request
from evaluate.util import scrub

KEY_ENV = "GEMINI_API_KEY"
KEY_HELP = "GEMINI_API_KEY missing or invalid: put it in .env"
TIMEOUT_MS = 120_000
# A hard limit on the whole call. The SDK timeout above did not end a reply that stalled mid-read: on 2026-11-29 two
# connections sat with no data for 12 and 25 minutes. Past this limit the call becomes a retryable error.
DEADLINE_S = 300.0
# Google does not publish the pixel size it uses inside a media_resolution level (checked 2026-11-28),
# so no-resize cannot be proven. We (1) ask for the highest per-image level and (2) refuse any image whose
# long edge is above what the project designed for. Raise via the max_edge_px request param (REP-5 dial).
MAX_EDGE_PX = 1344
# Gemini 3-family models have no "thinking off": the lowest level is MINIMAL ("near-off"). "on" = HIGH.
THINKING_LEVELS = {"off": "MINIMAL", "on": "HIGH"}
SECRET = re.compile(r"AIza[0-9A-Za-z_\-]{20,}")
IMAGE_TOKENS_EXPECTED = 2240  # ULTRA_HIGH per image, docs/media-resolution (checked 2026-11-28)
# Gemma models on the Gemini API accept LOW, MEDIUM and HIGH only (a 400 for ULTRA_HIGH, tested 2026-11-29), so
# models.toml sets media_resolution = "HIGH" for them. The default stays ULTRA_HIGH for Gemini models.
MEDIA_LEVELS = ("LOW", "MEDIUM", "HIGH", "ULTRA_HIGH")
SAFETY_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "IMAGE_SAFETY", "RECITATION"}


def redact(text: str) -> str:
    return SECRET.sub("[hidden]", scrub(str(text)))


def check_image(png: bytes, max_edge: int) -> None:
    """Refuse silent resizing: only PNGs whose long edge is within max_edge go out."""
    try:
        with Image.open(io.BytesIO(png)) as im:
            fmt, size = im.format, im.size
    except Exception:
        raise AdapterError(400, "The image is not a readable PNG; refusing to send it.") from None
    if fmt != "PNG" or max(size) > max_edge:
        raise AdapterError(400, f"Image {size[0]}x{size[1]} {fmt} could be resized or rejected by Gemini "
                                f"(limit {max_edge}px long edge, PNG). Refusing a silent resize.")


def quota_info(exc: Exception) -> tuple[str, str, float] | None:
    """(quota id, quota value, retry seconds) from a 429's error details, or None if there are none."""
    body = getattr(exc, "details", None)
    err = body.get("error", body) if isinstance(body, dict) else {}
    quota_id, value, delay = "", "?", 0.0
    for d in err.get("details", []) if isinstance(err, dict) else []:
        kind = str(d.get("@type", "")) if isinstance(d, dict) else ""
        if kind.endswith("QuotaFailure"):
            for v in d.get("violations", []):
                quota_id = quota_id or str(v.get("quotaId", ""))
                value = str(v.get("quotaValue", value)) if v.get("quotaId") else value
        elif kind.endswith("RetryInfo"):
            try:
                delay = float(str(d.get("retryDelay", "0")).rstrip("s"))
            except ValueError:
                pass
    return (quota_id, value, delay) if quota_id or delay else None


def map_error(exc: Exception, model: str = "") -> AdapterError:
    code = getattr(exc, "code", None)
    msg = redact(getattr(exc, "message", None) or exc)
    status = redact(getattr(exc, "status", None) or "")
    if code == 429:
        q = quota_info(exc)
        if q and ("PerDay" in q[0] or q[2] > 300):  # a daily limit: retrying only burns the call budget
            return AdapterError(429, f"Gemini daily quota exhausted for {model or 'this model'} (limit {q[1]}/day); resets in about "
                                     f"{q[2] / 3600:.0f}h. Enable billing or use another model.", quota_exhausted=True)
    if isinstance(code, int):
        keyish = "API key" in msg or "API_KEY" in msg
        if code == 401 or (code in (400, 403) and keyish):
            return AdapterError(401 if code != 403 else 403, KEY_HELP)
        if code == 403:  # permission or region, not a bad key: show Google's own words
            return AdapterError(403, f"Gemini denied access (403 {status}): {msg[:300]}. Check model access and region for this key.")
        return AdapterError(code, f"Gemini error {code} {status}: {msg[:300]}")
    return AdapterError(None, f"Gemini connection problem ({type(exc).__name__}): {msg[:200]}")


class DeadlinePassed(Exception):
    pass


def within_deadline(fn, seconds: float):
    """fn() in a background thread; DeadlinePassed if it has not returned after `seconds`.
    A stalled thread can't be stopped from outside, so it is left to finish or die with the process (it is a daemon)."""
    box: dict = {}

    def run():
        try:
            box["value"] = fn()
        except BaseException as exc:  # handed back to the caller below
            box["error"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise DeadlinePassed()
    if "error" in box:
        raise box["error"]
    return box["value"]


class GeminiAdapter(Adapter):
    name = "gemini"

    def __init__(self, model_id: str, client=None, deadline_s: float = DEADLINE_S):
        super().__init__(model_id)
        self._client = client
        self.deadline_s = deadline_s
        self._checked_tokens = False

    def client(self):
        if self._client is None:
            key = os.environ.get(KEY_ENV, "").strip()
            if not key:
                raise AdapterError(401, KEY_HELP)
            from google import genai
            from google.genai import types
            self._client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=TIMEOUT_MS))
        return self._client

    def build(self, request: Request):
        from google.genai import types
        p = request.params
        parts = []
        if request.image_png_bytes is not None:
            check_image(request.image_png_bytes, int(p.get("max_edge_px", MAX_EDGE_PX)))
            media = str(p.get("media_resolution") or "ULTRA_HIGH").upper()
            if media not in MEDIA_LEVELS:
                raise AdapterError(400, f"media_resolution must be one of {', '.join(MEDIA_LEVELS)}, not {media!r} (config/models.toml)")
            parts.append(types.Part(
                inline_data=types.Blob(data=request.image_png_bytes, mime_type="image/png"),
                media_resolution=types.PartMediaResolution(level=getattr(types.PartMediaResolutionLevel, f"MEDIA_RESOLUTION_{media}"))))
        parts.append(types.Part(text=request.user_text))
        level = THINKING_LEVELS[p.get("thinking", "off")]
        config = types.GenerateContentConfig(
            system_instruction=request.system, temperature=p.get("temperature", 0),
            max_output_tokens=int(p.get("max_output_tokens", 64)),
            thinking_config=types.ThinkingConfig(thinking_level=level))
        return [types.Content(role="user", parts=parts)], config

    def check_media_resolution(self, request: Request, in_tokens: int) -> None:
        """After the first image call, warn (never stop) if the prompt is far smaller than ULTRA_HIGH implies."""
        if request.image_png_bytes is None or self._checked_tokens:
            return
        if str(request.params.get("media_resolution") or "ULTRA_HIGH").upper() != "ULTRA_HIGH" or in_tokens <= 0:
            return  # no published token count for the other levels; Gemma replies may not report prompt tokens
        self._checked_tokens = True
        if in_tokens < 0.6 * IMAGE_TOKENS_EXPECTED:
            print(f"WARNING: the first image call used only {in_tokens} prompt tokens; about {IMAGE_TOKENS_EXPECTED} are expected at "
                  "ULTRA_HIGH media resolution. The setting may have been ignored and the image downscaled. Check before trusting results.",
                  file=sys.stderr)

    def answer(self, request: Request) -> Reply:
        contents, config = self.build(request)
        client = self.client()
        try:
            resp = within_deadline(lambda: client.models.generate_content(model=self.model_id, contents=contents, config=config),
                                   self.deadline_s)
        except DeadlinePassed:
            raise AdapterError(None, f"Gemini gave no reply within {self.deadline_s:.0f}s (the connection stalled); retrying") from None
        except Exception as exc:  # SDK errors, timeouts, dropped connections
            raise map_error(exc, self.model_id) from None
        u = resp.usage_metadata
        reply_tokens = int(getattr(u, "candidates_token_count", 0) or 0)
        thought_tokens = int(getattr(u, "thoughts_token_count", 0) or 0)
        usage = {"in_tokens": int(getattr(u, "prompt_token_count", 0) or 0), "out_tokens": reply_tokens + thought_tokens,
                 "reply_tokens": reply_tokens, "thought_tokens": thought_tokens}
        self.check_media_resolution(request, usage["in_tokens"])
        status = "ok"
        block = getattr(resp.prompt_feedback, "block_reason", None)
        cands = resp.candidates or []
        reason = str(getattr(cands[0].finish_reason, "name", cands[0].finish_reason)) if cands and cands[0].finish_reason else ""
        if block or reason in SAFETY_REASONS:
            status = "safety"
        elif reason and reason not in ("STOP", "FINISH_REASON_UNSPECIFIED"):
            status = reason.lower()
        text = "".join(pt.text or "" for pt in (cands[0].content.parts or []) if not pt.thought) if cands and cands[0].content else ""
        return Reply(redact(text), usage, status)
