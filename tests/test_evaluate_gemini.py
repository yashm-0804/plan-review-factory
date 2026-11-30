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
    """Built from the real google-genai 3.6.1 types, so a wrong field name in the adapter fails."""
    from google.genai import types
    cand = types.Candidate(finish_reason=finish, content=types.Content(role="model", parts=[
        types.Part(text="hidden thinking", thought=True), types.Part(text=text)]))
    return types.GenerateContentResponse(candidates=[cand], usage_metadata=types.GenerateContentResponseUsageMetadata(
        prompt_token_count=2300, candidates_token_count=5, thoughts_token_count=thoughts))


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
    assert reply.usage == {"in_tokens": 2300, "out_tokens": 45, "reply_tokens": 5, "thought_tokens": 40}  # thinking is billed as output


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
    assert cfg.adapter == "gemini" and cfg.api_key_env == "GEMINI_API_KEY" and cfg.rpm == 60 and cfg.max_concurrency == 4
    assert (cfg.price_in_per_m, cfg.price_out_per_m) == (1.50, 7.50) and cfg.thinking == "off"


def real_client(handler):
    """The real google-genai client talking to a stub HTTP transport (no network, fake key)."""
    import httpx2
    from google import genai
    from google.genai import types
    http = httpx2.Client(transport=httpx2.MockTransport(handler))
    return genai.Client(api_key="fake-key-for-tests", http_options=types.HttpOptions(httpx_client=http))


def test_real_sdk_client_wire_format_and_usage_fields():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["url"] = str(request.url)
        return httpx2.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": "ANSWER: C"}]}, "finishReason": "STOP"}],
                                          "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3, "thoughtsTokenCount": 7}})
    import httpx2
    reply = GeminiAdapter("gemini-x", real_client(handler)).answer(req("on"))
    assert reply.text == "ANSWER: C" and reply.usage == {"in_tokens": 10, "out_tokens": 10, "reply_tokens": 3, "thought_tokens": 7}
    body = json.dumps(seen["body"])
    assert "inlineData" in body and "image/png" in body and "HIGH" in body and "ULTRA_HIGH" in body and "Question text" in body
    assert "fake-key-for-tests" not in seen["url"]


def test_real_sdk_403_permission_denied_is_not_called_a_key_problem():
    import httpx2

    def handler(request):
        return httpx2.Response(403, json={"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "Model not available in your region."}})
    with pytest.raises(AdapterError) as e:
        GeminiAdapter("m", real_client(handler)).answer(req())
    msg = str(e.value)
    assert e.value.status == 403 and "PERMISSION_DENIED" in msg and "region" in msg and "GEMINI_API_KEY missing" not in msg and not is_retryable(e.value)


def test_403_that_is_a_key_problem_keeps_plain_message():
    with pytest.raises(AdapterError) as e:
        GeminiAdapter("m", FakeClient(error=SdkErr(403, "API key not valid"))).answer(req())
    assert "put it in .env" in str(e.value)


def test_media_resolution_warning_once_when_image_tokens_too_low(capsys):
    low = ok_response()
    low.usage_metadata.prompt_token_count = 300
    ad = GeminiAdapter("m", FakeClient(low))
    ad.answer(req())
    ad.answer(req())
    err = capsys.readouterr().err
    assert err.count("WARNING") == 1 and "media resolution" in err.lower().replace("ULTRA_HIGH media resolution", "media resolution")
    GeminiAdapter("m", FakeClient()).answer(req())
    assert "WARNING" not in capsys.readouterr().err  # 2300 tokens is fine


def test_temperature_comes_from_params():
    client = FakeClient()
    GeminiAdapter("m", client).answer(req(temperature=0.7))
    assert client.calls[0][2].temperature == 0.7


class QuotaErr(Exception):
    """Mock of the SDK's 429 RESOURCE_EXHAUSTED error (shape seen on 2026-11-28; no live call)."""

    code, status = 429, "RESOURCE_EXHAUSTED"
    message = "You exceeded your current quota."
    details = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
            {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "56000s"}]}}


def test_daily_quota_429_is_not_retryable_and_stops_the_run():
    with pytest.raises(AdapterError) as e:
        GeminiAdapter("gem-x", FakeClient(error=QuotaErr())).answer(req())
    assert not is_retryable(e.value)
    assert str(e.value) == ("Gemini daily quota exhausted for gem-x (limit 20/day); resets in about 16h. "
                            "Enable billing or use another model.")


def test_daily_quota_stops_the_runner_at_once(tmp_path):
    from evaluate.resilience import Budget, FatalCallError, call_with_retry

    adapter = GeminiAdapter("gem-x", FakeClient(error=QuotaErr()))
    with pytest.raises(FatalCallError) as e:
        call_with_retry(adapter, req(), Budget(50, 5.0), 0, 0, None, sleep=lambda s: None)
    assert e.value.stop_run and "daily quota exhausted" in str(e.value) and len(adapter._client.calls) == 1


def test_per_minute_429_stays_retryable():
    class Minute(QuotaErr):
        details = {"error": {"details": [{"@type": "x.QuotaFailure", "violations": [{"quotaId": "GenerateRequestsPerMinute", "quotaValue": "5"}]},
                                         {"@type": "x.RetryInfo", "retryDelay": "20s"}]}}
    assert is_retryable(map_error(Minute()))


def test_gemma_media_resolution_from_config_and_cache_keys_unchanged():
    """Gemma refuses ULTRA_HIGH (400, 2026-11-29), so models.toml sets HIGH; models without the setting keep ULTRA_HIGH
    and the same params, so earlier cache keys still match."""
    client = FakeClient()
    GeminiAdapter("gemma-4-26b-a4b-it", client).answer(req(media_resolution="HIGH"))
    assert client.calls[0][1][0].parts[0].media_resolution.level.name == "MEDIA_RESOLUTION_HIGH"
    with pytest.raises(AdapterError):
        GeminiAdapter("gemma-x", FakeClient()).answer(req(media_resolution="HUGE"))
    models = load_models()
    assert models["gemini/gemma-4-26b-a4b-it"].params["media_resolution"] == "HIGH"
    assert "media_resolution" not in models["gemini/gemini-3.6-flash"].params
    assert models["gemini/gemma-4-26b-a4b-it"].price_in_per_m == 0 and models["ollama/gemma4:e4b"].price_out_per_m == 0


def test_a_stalled_call_becomes_a_retryable_error():
    """2026-11-29: a reply stalled mid-read for 25 minutes past the SDK timeout. The adapter must give up and let the retry loop work."""
    import threading
    from evaluate.adapters.base import AdapterError, is_retryable
    release = threading.Event()

    class Stalled(FakeClient):
        def generate_content(self, model, contents, config):
            release.wait(5)
            return self.response

    with pytest.raises(AdapterError) as e:
        GeminiAdapter("m", Stalled(), deadline_s=0.2).answer(req())
    release.set()
    assert is_retryable(e.value) and "no reply within" in str(e.value)
    assert GeminiAdapter("m", FakeClient(), deadline_s=5).answer(req()).text  # a normal call still works
