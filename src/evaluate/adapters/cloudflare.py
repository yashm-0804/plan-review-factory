"""The Cloudflare Workers AI adapter: sends one question (and its picture) to a model hosted by Cloudflare and returns the reply.

What this does: builds an OpenAI-style chat request (the picture goes in as a base64 data URL after the text), calls Cloudflare's OpenAI-compatible endpoint with the standard library only, and turns HTTP errors into AdapterError. A hard time limit covers the whole call. The reply's usage includes Cloudflare's own "neurons" figure (its free plan allows 10,000 a day).
What it reads: the account id from CLOUDFLARE_ACCOUNT_ID and the API token from CLOUDFLARE_API_TOKEN (environment or .env only); the image bytes and prompt text in the Request.
What it writes: nothing. Neither value is stored or put in an error message (both are replaced with [hidden]).
Errors (Cloudflare docs, developers.cloudflare.com/workers-ai/platform/errors, checked 2026-11-30): 3036 "account limited" (HTTP 429) = the day's free 10,000 neurons are used up, resets 00:00 UTC, so the run stops; 3040 "out of capacity" (429) and any 503 = busy, retried by the busy handling; 401/403 = a key problem (403 also for 5016 model terms not accepted, 5035 model needs the paid plan, 3023 account blocked).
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

ACCOUNT_ENV = "CLOUDFLARE_ACCOUNT_ID"
TOKEN_ENV = "CLOUDFLARE_API_TOKEN"
KEY_HELP = "CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN missing or invalid: put both in .env (Cloudflare dashboard > Workers AI)"
URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions"
TIMEOUT_S = 120
MAX_REQUEST_BYTES = 20 * 1024 * 1024  # a sanity cap; Cloudflare's own request limit is not published for images (checked 2026-11-30)
ACCOUNT_ID = re.compile(r"[0-9a-fA-F]{32}")
DAILY_LIMIT_CODE = 3036
BUSY_CODE = 3040
DAILY_TEXT = "Cloudflare's free allocation of 10,000 neurons a day is used up; it resets at 00:00 UTC. Try again after that."
THINK = re.compile(r"<think>.*?(?:</think>|\Z)", re.DOTALL | re.IGNORECASE)


def redact(text: str) -> str:
    """Hides the account id and token (their exact values from the environment) and any key-shaped text."""
    out = str(text)
    for env in (ACCOUNT_ENV, TOKEN_ENV):
        value = os.environ.get(env, "").strip()
        if len(value) >= 8:
            out = out.replace(value, "[hidden]")
    out = re.sub(r"/accounts/[0-9a-fA-F]{32}/", "/accounts/[hidden]/", out)
    return scrub(out)


def _errors(body: str) -> list[tuple[int | None, str]]:
    """(code, message) pairs from either error shape: {"errors":[{"code","message"}]} or {"error":{"message","code"}}."""
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        return []
    found: list[tuple[int | None, str]] = []
    if isinstance(data, dict):
        for e in data.get("errors") or []:
            if isinstance(e, dict):
                found.append((_int(e.get("code")), str(e.get("message") or "")))
        e = data.get("error")
        if isinstance(e, dict):
            found.append((_int(e.get("code")), str(e.get("message") or "")))
        elif isinstance(e, str):
            found.append((None, e))
    return found


def _int(x) -> int | None:
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def map_http_error(code: int, body: str, retry_after: str | None, model: str) -> AdapterError:
    errs = _errors(body)
    codes = {c for c, _ in errs if c is not None}
    detail = redact("; ".join(m for _, m in errs) or body)[:300]
    low = detail.lower()
    if DAILY_LIMIT_CODE in codes or "daily free allocation" in low or "10,000 neurons" in low:
        return AdapterError(429 if code == 200 else code, DAILY_TEXT, quota_exhausted=True)
    if code in (401, 403):
        if 5016 in codes:
            return AdapterError(403, f"Cloudflare needs the model's terms accepted for {model} (error 5016): {detail}")
        if 5035 in codes:
            return AdapterError(403, f"{model} needs Cloudflare's paid plan (error 5035). Pick another model in config/models.toml.")
        return AdapterError(code, KEY_HELP)
    if code == 429 or BUSY_CODE in codes:
        try:
            wait = float(retry_after) if retry_after else None
        except ValueError:
            wait = None
        return AdapterError(429, f"Cloudflare is out of capacity or rate-limited (per minute): {detail[:200]}", retry_after=wait)
    return AdapterError(code, f"Cloudflare error {code}: {detail}")


class CloudflareAdapter(Adapter):
    name = "cloudflare"

    def __init__(self, model_id: str, opener=None, deadline_s: float = DEADLINE_S):
        super().__init__(model_id)
        self._open = opener or urllib.request.urlopen
        self.deadline_s = deadline_s

    def build(self, request: Request) -> dict:
        p = request.params
        if p.get("thinking", "off") == "on":
            raise AdapterError(400, "The Cloudflare adapter has reasoning off only; set thinking = \"off\" in config/models.toml.")
        content: list[dict] = [{"type": "text", "text": request.user_text}]
        if request.image_png_bytes is not None:
            check_image(request.image_png_bytes, int(p.get("max_edge_px", MAX_EDGE_PX)))
            url = "data:image/png;base64," + base64.b64encode(request.image_png_bytes).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": url}})
        return {"model": self.model_id, "stream": False, "temperature": p.get("temperature", 0),
                "max_tokens": int(p.get("max_output_tokens", 64)),
                "messages": [{"role": "system", "content": request.system}, {"role": "user", "content": content}]}

    def _post(self, body: bytes, account: str, token: str) -> dict:
        req = urllib.request.Request(URL.format(account=account), body, {
            "Content-Type": "application/json", "Authorization": f"Bearer {token}", "User-Agent": "plan-review-factory/1.0"})
        try:
            with self._open(req, timeout=TIMEOUT_S) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise map_http_error(e.code, e.read().decode("utf-8", "replace"), e.headers.get("Retry-After") if e.headers else None,
                                 self.model_id) from None
        except urllib.error.URLError as e:
            raise AdapterError(None, f"Cloudflare connection problem: {redact(str(e.reason))[:200]}") from None
        except TimeoutError:
            raise AdapterError(None, f"Cloudflare took longer than {TIMEOUT_S}s") from None
        except (ConnectionError, http.client.HTTPException, json.JSONDecodeError, OSError) as e:
            raise AdapterError(None, f"Cloudflare reply was cut off ({type(e).__name__}); retrying") from None

    def answer(self, request: Request) -> Reply:
        account = os.environ.get(ACCOUNT_ENV, "").strip()
        token = os.environ.get(TOKEN_ENV, "").strip()
        if not account or not token or not ACCOUNT_ID.fullmatch(account):  # the id goes into the URL: only 32 hex characters are allowed
            raise AdapterError(401, KEY_HELP)
        body = json.dumps(self.build(request)).encode()
        if len(body) > MAX_REQUEST_BYTES:
            raise AdapterError(400, "Request is over 20 MB; refusing to send it.")
        try:
            data = within_deadline(lambda: self._post(body, account, token), self.deadline_s)
        except DeadlinePassed:
            raise AdapterError(None, f"Cloudflare gave no reply within {self.deadline_s:.0f}s (the connection stalled); retrying") from None
        if isinstance(data, dict) and data.get("success") is False:  # an error sent with HTTP 200
            raise map_http_error(200, json.dumps(data), None, self.model_id)
        choice = ((data or {}).get("choices") or [{}])[0]
        text = THINK.sub("", str((choice.get("message") or {}).get("content") or "")).strip()
        u = (data or {}).get("usage") or {}
        usage = {"in_tokens": int(u.get("prompt_tokens") or 0), "out_tokens": int(u.get("completion_tokens") or 0)}
        if u.get("neurons") is not None:
            usage["neurons"] = float(u["neurons"])
        reason = str(choice.get("finish_reason") or "stop")
        return Reply(redact(text), usage, "ok" if reason == "stop" else reason.lower())
