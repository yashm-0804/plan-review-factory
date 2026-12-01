"""The three-vendor demo: the Cloudflare adapter, its config entries, the demo cards for Ollama and Cloudflare, and busy handling in the demo."""

import json
import threading
import urllib.error

import pytest

from demo.server import DEMO_MODELS
from evaluate.adapters import ADAPTERS, adapter_info, make_adapter
from evaluate.adapters.base import AdapterError, Request, is_retryable
from evaluate.adapters.cloudflare import KEY_HELP, CloudflareAdapter, map_http_error
from evaluate.adapters.ollama import OllamaAdapter
from evaluate.config import load_models
from evaluate.resilience import is_busy
from test_demo import Opener, ScriptedAdapter, all_ok_adapters, fresh_app, generated_root, http_error, png, set_keys  # noqa: F401

ACCOUNT = "0123456789abcdef0123456789abcdef"
TOKEN = "cfTOKEN" + "x" * 30


@pytest.fixture
def cf_env(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", ACCOUNT)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)


def req(image=True, thinking="off"):
    return Request("sys", "Question?", png() if image else None, {"temperature": 0, "max_output_tokens": 400, "thinking": thinking})


OK = {"choices": [{"message": {"content": "ANSWER: D4"}, "finish_reason": "stop"}],
      "usage": {"prompt_tokens": 1655, "completion_tokens": 7, "neurons": 53.1}}


def test_request_shape_reply_and_neurons(cf_env):
    op = Opener(OK)
    reply = CloudflareAdapter("@cf/mistralai/mistral-small-3.1-24b-instruct", opener=op).answer(req())
    r, body, timeout = op.calls[0]
    assert r.full_url == f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai/v1/chat/completions"
    assert r.get_header("Authorization") == f"Bearer {TOKEN}"
    assert body["model"] == "@cf/mistralai/mistral-small-3.1-24b-instruct" and body["max_tokens"] == 400 and body["temperature"] == 0
    user = body["messages"][1]["content"]
    assert user[0] == {"type": "text", "text": "Question?"} and user[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert body["messages"][0] == {"role": "system", "content": "sys"} and timeout > 0
    assert reply.text == "ANSWER: D4" and reply.raw_status == "ok"
    assert reply.usage == {"in_tokens": 1655, "out_tokens": 7, "neurons": 53.1}


def test_no_image_length_status_and_no_thinking(cf_env):
    cut = Opener({"choices": [{"message": {"content": "cut"}, "finish_reason": "length"}], "usage": {}})
    reply = CloudflareAdapter("m", opener=cut).answer(req(image=False))
    assert cut.calls[0][1]["messages"][1]["content"] == [{"type": "text", "text": "Question?"}]
    assert reply.raw_status == "length" and reply.usage == {"in_tokens": 0, "out_tokens": 0}
    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=Opener(OK)).answer(req(thinking="on"))
    assert ei.value.status == 400


def test_missing_or_odd_keys_are_fatal_and_never_reach_the_network(monkeypatch):
    op = Opener(OK)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", ACCOUNT)
    for setup in ("no token", "no account", "account id with a path in it"):
        if setup == "no account":
            monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
            monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID")
        if setup.startswith("account id"):
            monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "../../evil")
        with pytest.raises(AdapterError) as ei:
            CloudflareAdapter("m", opener=op).answer(req())
        assert ei.value.status == 401 and str(ei.value) == KEY_HELP and not is_retryable(ei.value)
    assert op.calls == []


@pytest.mark.parametrize("code", [401, 403])
def test_auth_errors_are_fatal_with_a_key_hint(cf_env, code):
    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=Opener(error=http_error(code, "{}"))).answer(req())
    assert ei.value.status == code and str(ei.value) == KEY_HELP and not is_retryable(ei.value)


def test_403_for_model_terms_and_paid_models_say_so():
    terms = map_http_error(403, json.dumps({"errors": [{"code": 5016, "message": "agree to the Llama terms"}]}), None, "m")
    paid = map_http_error(403, json.dumps({"errors": [{"code": 5035, "message": "x"}]}), None, "m")
    assert "terms" in str(terms) and "paid plan" in str(paid) and not is_retryable(terms) and not is_retryable(paid)


def test_daily_neurons_used_up_is_fatal_and_not_busy(cf_env):
    body = json.dumps({"success": False, "errors": [{"code": 3036, "message": "you have used up your daily free allocation of 10,000 neurons"}]})
    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=Opener(error=http_error(429, body))).answer(req())
    e = ei.value
    assert e.quota_exhausted and not is_retryable(e) and not is_busy(e) and e.status == 429
    assert "00:00 UTC" in str(e) and "10,000 neurons" in str(e)
    # worded differently and without a code: still the daily limit
    e2 = map_http_error(429, json.dumps({"error": {"message": "Account exceeded the daily free allocation"}}), None, "m")
    assert e2.quota_exhausted


def test_out_of_capacity_and_503_are_busy_not_fatal(cf_env):
    body = json.dumps({"errors": [{"code": 3040, "message": "Capacity temporarily exceeded, please try again."}]})
    e = map_http_error(429, body, "5", "m")
    assert is_busy(e) and is_retryable(e) and e.retry_after == 5.0 and not e.quota_exhausted
    assert is_busy(map_http_error(429, "slow down", None, "m"))
    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=Opener(error=http_error(503, "unavailable"))).answer(req())
    assert is_busy(ei.value)
    e500 = map_http_error(500, "boom", None, "m")
    assert is_retryable(e500) and not is_busy(e500)
    assert not is_retryable(map_http_error(400, json.dumps({"errors": [{"code": 5007, "message": "No such model"}]}), None, "m"))


def test_account_id_and_token_never_appear_in_errors_or_replies(cf_env):
    leak = json.dumps({"errors": [{"code": 1, "message": f"bad {TOKEN} at /accounts/{ACCOUNT}/ai"}]})
    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=Opener(error=http_error(400, leak))).answer(req())
    assert TOKEN not in str(ei.value) and ACCOUNT not in str(ei.value) and "[hidden]" in str(ei.value)
    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=Opener(error=urllib.error.URLError(f"no route to /accounts/{ACCOUNT}/ai {TOKEN}"))).answer(req())
    assert ei.value.status is None and is_retryable(ei.value) and TOKEN not in str(ei.value) and ACCOUNT not in str(ei.value)
    echo = Opener({"choices": [{"message": {"content": f"ANSWER: A {TOKEN}"}, "finish_reason": "stop"}], "usage": {}})
    assert TOKEN not in CloudflareAdapter("m", opener=echo).answer(req()).text


def test_a_stalled_connection_hits_the_deadline_and_error_in_a_200_is_mapped(cf_env):
    gate = threading.Event()

    def slow(r, timeout):
        gate.wait(5)
        raise AssertionError

    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=slow, deadline_s=0.2).answer(req())
    gate.set()
    assert ei.value.status is None and "no reply within" in str(ei.value)
    sneaky = Opener({"success": False, "errors": [{"code": 3036, "message": "daily"}]})
    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=sneaky).answer(req())
    assert ei.value.quota_exhausted


def test_oversize_image_refused_and_adapter_registered(cf_env):
    with pytest.raises(AdapterError) as ei:
        CloudflareAdapter("m", opener=Opener(OK)).answer(Request("s", "q", png(3000, 2000), {}))
    assert ei.value.status == 400
    assert isinstance(make_adapter("cloudflare", "m"), CloudflareAdapter) and "cloudflare" in ADAPTERS
    info = adapter_info("cloudflare")
    assert info["adapter"] == "cloudflare" and info["adapter_version"] == "cloudflare-adapter-1" and info["deadline_s"] > 0


def test_models_toml_has_the_three_vendors():
    cfgs = load_models()
    assert {r for r, _ in DEMO_MODELS} <= set(cfgs)
    cf, ol, gq = cfgs["cloudflare/mistral-small-3.1"], cfgs["ollama/llama3.2-vision:11b"], cfgs["groq/qwen3.8-27b"]
    assert cf.model_id == "@cf/mistralai/mistral-small-3.1-24b-instruct" and cf.max_output_tokens == 400 and cf.thinking == "off"
    assert cf.price_in_per_m == cf.price_out_per_m == 0 and 1 <= cf.max_concurrency <= 2
    assert ol.model_id == "llama3.2-vision:11b" and ol.max_concurrency == 1 and ol.max_output_tokens == 512 and ol.price_in_per_m == 0
    assert gq.tpm_out == 1000 and gq.rpm == 1
    sc = cfgs["cloudflare/llama-4-scout"]  # the Meta card since Ollama 0.40.19 cannot load llama3.2-vision
    assert sc.model_id == "@cf/meta/llama-4-scout-17b-16e-instruct" and sc.price_in_per_m == sc.price_out_per_m == 0
    assert "gemini/gemma-4-26b-a4b-it" in cfgs  # stays for the full evaluation


def test_groq_pacing_with_tpm_out_still_allows_one_question_a_minute():
    from evaluate.resilience import make_pacer
    t = {"now": 0.0}
    c = load_models()["groq/qwen3.8-27b"]
    pacer = make_pacer(c.rpm, c.max_concurrency, c.tpm_out, c.max_output_tokens, clock=lambda: t["now"], sleep=lambda s: t.update(now=t["now"] + s))
    grants = []
    for _ in range(3):
        pacer.acquire()
        grants.append(t["now"])
    assert grants[1] - grants[0] >= 54 and grants[2] - grants[1] >= 54


# ---------- demo cards ----------
def card(app, ref):
    return {m["ref"]: m for m in app.status()["models"]}[ref]


def test_cards_are_three_vendors_with_vendor_names():
    labels = [label for _, label in DEMO_MODELS]
    assert [r for r, _ in DEMO_MODELS] == ["groq/qwen3.8-27b", "cloudflare/llama-4-scout", "cloudflare/mistral-small-3.1"]
    assert "Alibaba" in labels[0] and "Meta" in labels[1] and "Mistral" in labels[2]


LOCAL_CARDS = (("groq/qwen3.8-27b", "Qwen"), ("ollama/llama3.2-vision:11b", "Llama 3.2 Vision (Meta, local)"),
               ("cloudflare/mistral-small-3.1", "Mistral"))  # a local card, as the demo had before Ollama 0.40.19 dropped mllama


def use_local_card(monkeypatch):
    import demo.server
    monkeypatch.setattr(demo.server, "DEMO_MODELS", LOCAL_CARDS)


def test_ollama_not_running_is_a_red_card_and_the_others_carry_on(generated_root, tmp_path, monkeypatch):  # noqa: F811
    set_keys(monkeypatch)
    use_local_card(monkeypatch)
    adapters = all_ok_adapters()
    adapters["ollama/llama3.2-vision:11b"] = OllamaAdapter("llama3.2-vision:11b",
                                                           opener=Opener(error=urllib.error.URLError(ConnectionRefusedError())))
    app = fresh_app(generated_root, tmp_path, adapters)
    assert app.start_test(False)[0] == 200
    c = card(app, "ollama/llama3.2-vision:11b")
    assert c["state"] == "failed" and "Ollama is not running" in c["message"] and "ollama serve" in c["message"]
    assert card(app, "groq/qwen3.8-27b")["state"] == "done" and card(app, "cloudflare/mistral-small-3.1")["state"] == "done"
    assert app.status()["all_finished"]


def test_ollama_model_missing_says_to_pull_it(generated_root, tmp_path, monkeypatch):  # noqa: F811
    set_keys(monkeypatch)
    use_local_card(monkeypatch)
    adapters = all_ok_adapters()
    adapters["ollama/llama3.2-vision:11b"] = OllamaAdapter("llama3.2-vision:11b", opener=Opener(error=http_error(404, "model not found")))
    app = fresh_app(generated_root, tmp_path, adapters)
    app.start_test(False)
    c = card(app, "ollama/llama3.2-vision:11b")
    assert c["state"] == "failed" and "ollama pull llama3.2-vision:11b" in c["message"]
    assert card(app, "groq/qwen3.8-27b")["state"] == "done"


def test_missing_cloudflare_account_or_token_fails_only_that_card(generated_root, tmp_path, monkeypatch):  # noqa: F811
    for gone, word in (("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_ACCOUNT_ID"), ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_API_TOKEN")):
        set_keys(monkeypatch)
        monkeypatch.delenv(gone)
        adapters = all_ok_adapters()
        app = fresh_app(generated_root, tmp_path / gone, adapters)
        app.start_test(False)
        c = card(app, "cloudflare/mistral-small-3.1")
        assert c["state"] == "failed" and f"No {word} yet" in c["message"] and adapters["cloudflare/mistral-small-3.1"].calls == 0
        assert card(app, "groq/qwen3.8-27b")["state"] == "done"


def test_daily_cloudflare_limit_ends_the_card_with_the_reset_time(generated_root, tmp_path, monkeypatch):  # noqa: F811
    set_keys(monkeypatch)
    adapters = all_ok_adapters()
    body = json.dumps({"errors": [{"code": 3036, "message": "daily"}]})
    from evaluate.adapters.cloudflare import CloudflareAdapter as CF
    adapters["cloudflare/mistral-small-3.1"] = CF("m", opener=Opener(error=http_error(429, body)))
    app = fresh_app(generated_root, tmp_path, adapters)
    app.start_test(False)
    c = card(app, "cloudflare/mistral-small-3.1")
    assert c["state"] == "failed" and "00:00 UTC" in c["message"]


def test_demo_waits_through_busy_replies_instead_of_failing(generated_root, tmp_path, monkeypatch):  # noqa: F811
    set_keys(monkeypatch)
    monkeypatch.setattr("evaluate.resilience.SHORT_PAUSE_BASE", 0.01)

    class Flaky(ScriptedAdapter):
        def answer(self, request):
            self.tries = getattr(self, "tries", 0) + 1
            if self.tries <= 2:
                raise AdapterError(503, "high demand")
            return super().answer(request)

    adapters = all_ok_adapters()
    adapters["cloudflare/mistral-small-3.1"] = flaky = Flaky()
    app = fresh_app(generated_root, tmp_path, adapters)
    app.start_test(False)
    c = card(app, "cloudflare/mistral-small-3.1")
    assert c["state"] == "done" and c["answered"] == c["total"] and flaky.tries == c["total"] + 2


def test_value_replies_are_scored_and_marked_in_the_demo(generated_root, tmp_path, monkeypatch):  # noqa: F811
    set_keys(monkeypatch)
    adapters = all_ok_adapters()
    app = fresh_app(generated_root, tmp_path, adapters)
    item = app.test_items[0]
    right = next(o for o in item["options"] if o["letter"] == item["answer_letter"])["value"]
    text = "ANSWER: " + (", ".join(right) if isinstance(right, list) else str(right))
    adapters["cloudflare/mistral-small-3.1"] = ScriptedAdapter(text)
    app.start_test(False)
    row = app.models[2].rows[item["item_id"]]
    assert row["parse_status"] == "value" and row["parsed_letter"] == item["answer_letter"] and row["correct"]


def test_letter_and_a_different_value_line_is_not_guessed():
    """Post-merge review 2026-12-01: 'answer: B' in reasoning, then 'ANSWER: D4' (option C), used to give B."""
    from evaluate.parser import parse_reply
    opts = [{"letter": "A", "value": "D1"}, {"letter": "B", "value": "D3"}, {"letter": "C", "value": "D4"}]
    assert parse_reply("I first thought ANSWER: B\nbut no.\nANSWER: D4", "ok", "ABC", opts) == (None, "unparseable")
    assert parse_reply("ANSWER: C\nANSWER: D4", "ok", "ABC", opts) == ("C", "ok")  # the same option, two ways
    assert parse_reply("R4's door is D3.\nANSWER: B", "ok", "ABC", opts) == ("B", "ok")
