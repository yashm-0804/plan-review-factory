"""Tests for the Ollama adapter, with a fake HTTP opener: no server, no model download."""

import base64
import io
import json
import urllib.error

import pytest
from PIL import Image

from evaluate.adapters import make_adapter
from evaluate.adapters.base import AdapterError, Request, is_retryable
from evaluate.adapters.ollama import DEFAULT_HOST, OllamaAdapter, host


def png(w=1344, h=896):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, body=None, error=None):
        self.calls, self.error = [], error
        self.body = body or {"message": {"role": "assistant", "content": "ANSWER: C", "thinking": "secret reasoning"},
                             "done_reason": "stop", "prompt_eval_count": 300, "eval_count": 12}

    def __call__(self, req, timeout):
        self.calls.append((req.full_url, json.loads(req.data), timeout))
        if self.error:
            raise self.error
        return Resp(json.dumps(self.body).encode())


def req(thinking="off", image=True):
    return Request("sys prompt", "Question text", png() if image else None, {"temperature": 0, "max_output_tokens": 512, "thinking": thinking})


def test_request_shape_and_reply():
    op = Opener()
    reply = OllamaAdapter("gemma4:e4b", opener=op).answer(req())
    url, body, _ = op.calls[0]
    assert url == DEFAULT_HOST + "/api/chat"
    assert body["model"] == "gemma4:e4b" and body["stream"] is False and body["think"] is False
    assert body["options"] == {"temperature": 0, "num_predict": 512, "seed": 0}
    sys_msg, user = body["messages"]
    assert sys_msg == {"role": "system", "content": "sys prompt"}
    assert user["content"] == "Question text" and base64.b64decode(user["images"][0]) == png()
    assert (reply.text, reply.raw_status, reply.usage) == ("ANSWER: C", "ok", {"in_tokens": 300, "out_tokens": 12})  # thinking text dropped


def test_thinking_on_no_image_and_length_stop():
    op = Opener({"message": {"content": "ANSWER"}, "done_reason": "length", "eval_count": 512})
    reply = OllamaAdapter("m", opener=op).answer(req("on", image=False))
    body = op.calls[0][1]
    assert body["think"] is True and "images" not in body["messages"][1]
    assert reply.raw_status == "length"


def test_refuses_oversized_image():
    with pytest.raises(AdapterError):
        OllamaAdapter("m", opener=Opener()).answer(Request("s", "q", png(2000, 1000), {}))


def test_not_running_and_missing_model_stop_the_run():
    down = OllamaAdapter("m", opener=Opener(error=urllib.error.URLError(ConnectionRefusedError(61, "refused"))))
    with pytest.raises(AdapterError) as e:
        down.answer(req())
    assert "ollama serve" in str(e.value) and not is_retryable(e.value)
    missing = urllib.error.HTTPError(DEFAULT_HOST, 404, "not found", {}, io.BytesIO(b'{"error":"model not found"}'))
    with pytest.raises(AdapterError) as e:
        OllamaAdapter("gemma4:e4b", opener=Opener(error=missing)).answer(req())
    assert "ollama pull gemma4:e4b" in str(e.value) and e.value.quota_exhausted


def test_server_error_is_retryable():
    busy = urllib.error.HTTPError(DEFAULT_HOST, 500, "busy", {}, io.BytesIO(b"overloaded"))
    with pytest.raises(AdapterError) as e:
        OllamaAdapter("m", opener=Opener(error=busy)).answer(req())
    assert e.value.status == 500 and is_retryable(e.value)


def test_host_from_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "10.0.0.5:11434")
    assert host() == "http://10.0.0.5:11434"
    monkeypatch.setenv("MY_OLLAMA", "https://box.local/")
    assert make_adapter("ollama", "m", "MY_OLLAMA").url == "https://box.local/api/chat"


def test_dropped_or_half_reply_is_retryable():
    """Review CR-1: Ollama killed or out of memory mid-call must be retried, not crash the whole evaluation."""
    import http.client
    for err in (ConnectionResetError(54, "reset"), http.client.RemoteDisconnected("gone"), http.client.IncompleteRead(b"{")):
        with pytest.raises(AdapterError) as e:
            OllamaAdapter("m", opener=Opener(error=err)).answer(req())
        assert e.value.status is None and is_retryable(e.value)


def test_truncated_reply_is_not_scored_from_a_stray_letter():
    from evaluate.parser import parse_reply
    assert parse_reply("Looking at D4 ... so maybe B or", "length") == (None, "unparseable")
    assert parse_reply("Looking at D4 ... so maybe B or", "max_tokens") == (None, "unparseable")
    assert parse_reply("reasoning\nANSWER: C", "length") == ("C", "ok")  # an ANSWER line still counts
    assert parse_reply("so B", "ok") == ("B", "fallback")
