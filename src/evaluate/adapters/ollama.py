"""The Ollama adapter: asks a model running on this computer (free, no key, no daily limit).

What this does: sends one question (and its picture) to a local Ollama server's /api/chat, and returns the reply.
Thinking on or off is passed as Ollama's `think` flag; the model's thinking text is never scored.
What it reads: the server address from the environment variable named by base_url_env (default OLLAMA_HOST),
falling back to http://127.0.0.1:11434; the image bytes and prompt text in the Request.
What it writes: nothing. Ollama must be running (`ollama serve`) with the model downloaded (`ollama pull <model>`).
Note: the model's own vision encoder resizes every picture internally, as all vision models do; we still refuse
pictures above the designed size so nothing is resized before the model sees it.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import urllib.error
import urllib.request

from evaluate.adapters.base import Adapter, AdapterError, Reply, Request
from evaluate.adapters.gemini import MAX_EDGE_PX, check_image
from evaluate.util import scrub

DEFAULT_HOST = "http://127.0.0.1:11434"
TIMEOUT_S = 600  # a local model can be slow, especially with thinking on
SEED = 0  # fixed sampling seed, together with temperature 0, so reruns give the same reply


def host(env_name: str | None = None) -> str:
    url = os.environ.get(env_name or "OLLAMA_HOST", "").strip() or DEFAULT_HOST
    if not url.startswith(("http://", "https://")):
        url = "http://" + url  # Ollama itself accepts OLLAMA_HOST=127.0.0.1:11434
    return url.rstrip("/")


class OllamaAdapter(Adapter):
    name = "ollama"

    def __init__(self, model_id: str, base_url_env: str | None = None, opener=None):
        super().__init__(model_id)
        self.url = host(base_url_env) + "/api/chat"
        self._open = opener or urllib.request.urlopen

    def build(self, request: Request) -> dict:
        p = request.params
        user: dict = {"role": "user", "content": request.user_text}
        if request.image_png_bytes is not None:
            check_image(request.image_png_bytes, int(p.get("max_edge_px", MAX_EDGE_PX)))
            user["images"] = [base64.b64encode(request.image_png_bytes).decode("ascii")]
        return {"model": self.model_id, "stream": False, "think": p.get("thinking", "off") == "on",
                "options": {"temperature": p.get("temperature", 0), "num_predict": int(p.get("max_output_tokens", 64)), "seed": SEED},
                "messages": [{"role": "system", "content": request.system}, user]}

    def answer(self, request: Request) -> Reply:
        body = json.dumps(self.build(request)).encode()
        req = urllib.request.Request(self.url, body, {"Content-Type": "application/json"})
        try:
            with self._open(req, timeout=TIMEOUT_S) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            detail = scrub(e.read().decode("utf-8", "replace"))[:200]
            if e.code == 404:  # model not downloaded: every call would fail, so stop the run
                raise AdapterError(404, f"Ollama has no model '{self.model_id}'. Download it with: ollama pull {self.model_id}",
                                   quota_exhausted=True) from None
            raise AdapterError(e.code, f"Ollama error {e.code}: {detail}") from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, ConnectionRefusedError):  # not running: retrying will not help
                raise AdapterError(None, f"Ollama is not running at {self.url}. Start it with: ollama serve",
                                   quota_exhausted=True) from None
            raise AdapterError(None, f"Ollama connection problem: {scrub(str(e.reason))[:200]}") from None
        except TimeoutError:
            raise AdapterError(None, f"Ollama took longer than {TIMEOUT_S}s") from None
        except (ConnectionError, http.client.HTTPException, json.JSONDecodeError, OSError) as e:
            # the server dropped mid-reply (killed, out of memory) or sent half a body: retry instead of ending the run
            raise AdapterError(None, f"Ollama reply was cut off ({type(e).__name__}); retrying") from None
        msg = data.get("message") or {}
        usage = {"in_tokens": int(data.get("prompt_eval_count") or 0), "out_tokens": int(data.get("eval_count") or 0)}
        reason = str(data.get("done_reason") or "stop")
        status = "ok" if reason == "stop" else reason.lower()  # "length" when the reply hit max_output_tokens
        return Reply(scrub(str(msg.get("content") or "")), usage, status)
