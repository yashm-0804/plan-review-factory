"""Tests for the Gemini adapter, all with a fake SDK client: no network, no real key."""

import io
import json

import pytest
from PIL import Image

from evaluate.adapters.base import AdapterError, Request, is_retryable
from evaluate.adapters.gemini import GeminiAdapter, map_error
from evaluate.cache import Cache, build_record, cache_path
from evaluate.config import load_models
from evaluate.resilience import Budget, FatalCallError, call_with_retry

FAKE_KEY = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKE123456"


def png(w=1344, h=896):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def ok_response(text="ANSWER: B", finish="STOP", thoughts=40):
    part = Obj(text=text, thought=False)
    cand = Obj(finish_reason=Obj(name=finish), content=Obj(parts=[Obj(text="hidden thinking", thought=True), part]))
    return Obj(candidates=[cand], prompt_feedback=None,
               usage_metadata=Obj(prompt_token_count=2300, response_token_count=5, thoughts_token_count=thoughts))


class FakeClient:
    def __init__(self, response=None, error=None):
        self.calls, self.response, self.error = [], response or ok_response(), error
        self.models = self

    def generate_content(self, model, contents, config):
        self.calls.append((model, contents, config))
        if self.error:
            raise self.error
        return self.response


def req(thinking="off", image=True, **extra):
    return Request("sys prompt", "Question text", png() if image else None,
                   {"temperature": 0, "max_output_tokens": 256, "thinking": thinking, **extra})


def test_request_shape_image_text_and_thinking():
    client = FakeClient()
    reply = GeminiAdapter("gemini-x", client).answer(req("off"))
    model, contents, config = client.calls[0]
    parts = contents[0].parts
    assert model == "gemini-x"
    assert parts[0].inline_data.mime_type == "image/png" and parts[0].inline_data.data == png()
    assert parts[0].media_resolution.level.name == "MEDIA_RESOLUTION_ULTRA_HIGH"
    assert parts[1].text == "Question text"
    assert config.system_instruction == "sys prompt" and config.temperature == 0
    assert config.thinking_config.thinking_level.name == "MINIMAL"
    assert (reply.text, reply.raw_status) == ("ANSWER: B", "ok")  # thought parts are dropped
    assert reply.usage == {"in_tokens": 2300, "out_tokens": 45}  # thinking tokens are billed as output


def test_thinking_on_and_no_image():
    client = FakeClient()
    GeminiAdapter("gemini-x", client).answer(req("on", image=False))
    _, contents, config = client.calls[0]
    assert config.thinking_config.thinking_level.name == "HIGH"
    assert len(contents[0].parts) == 1 and contents[0].parts[0].text == "Question text"


def test_refuses_images_that_might_be_resized():
    client = FakeClient()
    ad = GeminiAdapter("gemini-x", client)
    big = Request("s", "q", png(2016, 1344), {"thinking": "off"})
    with pytest.raises(AdapterError) as e:
        ad.answer(big)
    assert e.value.status == 400 and "silent resize" in str(e.value) and not client.calls
    ad.answer(Request("s", "q", png(2016, 1344), {"thinking": "off", "max_edge_px": 2016}))  # explicit opt-in
    with pytest.raises(AdapterError):
        ad.answer(Request("s", "q", b"not a png", {}))


def test_safety_block_and_truncation_statuses():
    assert GeminiAdapter("m", FakeClient(ok_response("", "SAFETY"))).answer(req()).raw_status == "safety"
    assert GeminiAdapter("m", FakeClient(ok_response("AN", "MAX_TOKENS"))).answer(req()).raw_status == "max_tokens"


class SdkErr(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


@pytest.mark.parametrize("code,retry", [(429, True), (500, True), (503, True), (408, True), (409, True), (403, False)])
def test_error_mapping_retry_rules(code, retry):
    with pytest.raises(AdapterError) as e:
        GeminiAdapter("m", FakeClient(error=SdkErr(code, "boom"))).answer(req())
    assert e.value.status == code and is_retryable(e.value) is retry


def test_401_and_invalid_key_400_give_plain_message_and_no_retry():
    for code, msg in [(401, "unauthorized"), (400, "API key not valid. Please pass a valid API key.")]:
        with pytest.raises(AdapterError) as e:
            GeminiAdapter("m", FakeClient(error=SdkErr(code, msg))).answer(req())
        assert "GEMINI_API_KEY missing or invalid: put it in .env" in str(e.value) and not is_retryable(e.value)


def test_plain_400_not_retried_and_connection_error_retried():
    with pytest.raises(AdapterError) as e:
        GeminiAdapter("m", FakeClient(error=SdkErr(400, "bad request"))).answer(req())
    assert e.value.status == 400 and not is_retryable(e.value)
    assert map_error(TimeoutError("slow")).status is None


def test_retry_loop_retries_429_then_succeeds_and_fails_fast_on_401():
    class Flaky(FakeClient):
        def generate_content(self, model, contents, config):
            self.calls.append(1)
            if len(self.calls) < 3:
                raise SdkErr(429, "quota")
            return ok_response()
    c = Flaky()
    reply, attempts, _ = call_with_retry(GeminiAdapter("m", c), req(), Budget(10, 5), 0, 0, sleep=lambda s: None)
    assert attempts == 3 and reply.text == "ANSWER: B"
    with pytest.raises(FatalCallError) as e:
        call_with_retry(GeminiAdapter("m", FakeClient(error=SdkErr(401, "x"))), req(), Budget(10, 5), 0, 0, sleep=lambda s: None)
    assert "put it in .env" in str(e.value)


def test_missing_key_is_a_plain_401(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(AdapterError) as e:
        GeminiAdapter("m").answer(req())
    assert e.value.status == 401 and "GEMINI_API_KEY" in str(e.value)


def test_key_never_in_error_reply_or_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    echo = SdkErr(400, f"API key not valid {FAKE_KEY} bad")
    echo2 = SdkErr(500, f"server said key={FAKE_KEY}")
    for exc in (echo, echo2):
        with pytest.raises(AdapterError) as e:
            GeminiAdapter("m", FakeClient(error=exc)).answer(req())
        assert FAKE_KEY not in str(e.value)
    reply = GeminiAdapter("m", FakeClient(ok_response(f"ANSWER: A {FAKE_KEY}"))).answer(req())
    assert FAKE_KEY not in reply.text
    path = cache_path(tmp_path, "gemini", "m")
    Cache(path).append(build_record(cache_key="k", adapter="gemini", model_id="m", item_id="i", condition="image", prompt_version="v",
                                    image_pixel_sha256=None, reply_text=reply.text, usage=reply.usage, raw_status="ok",
                                    latency_ms=1, attempts=1))
    assert FAKE_KEY not in path.read_text()
    assert FAKE_KEY not in json.dumps(reply.__dict__)


def test_models_toml_gemini_entry_is_valid():
    cfg = load_models()["gemini/gemini-3.6-flash"]
    assert cfg.adapter == "gemini" and cfg.api_key_env == "GEMINI_API_KEY" and cfg.rpm and cfg.rpm <= 10
    assert cfg.price_in_per_m == 0 and cfg.thinking == "off"
