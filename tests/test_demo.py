"""Tests for the demo page: question selection, the Groq adapter, the server endpoints (with fake adapters), the missing-key card, replay-only, the path guard and escaping."""

import io
import json
import re
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PIL import Image

from demo import pages
from demo.select import select_demo_items
from demo.server import DEMO_MODELS, DemoApp, make_server, safe_file
from evaluate.adapters import make_adapter
from evaluate.adapters.base import Adapter, AdapterError, Reply, Request, is_retryable
from evaluate.adapters.groq import KEY_HELP, GroqAdapter
from evaluate.config import load_items
from evaluate.util import pixel_sha256

REPO = Path(__file__).resolve().parents[1]
EVIL = "<script>alert(1)</script>"


def png(w=1344, h=896):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


# ---------- Groq adapter ----------
class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, body=None, error=None):
        self.calls, self.error = [], error
        self.body = body or {"choices": [{"message": {"content": "ANSWER: B"}, "finish_reason": "stop"}],
                             "usage": {"prompt_tokens": 2500, "completion_tokens": 7}}

    def __call__(self, req, timeout):
        self.calls.append((req, json.loads(req.data), timeout))
        if self.error:
            raise self.error
        return Resp(json.dumps(self.body).encode())


def http_error(code, body="", headers=None):
    return urllib.error.HTTPError("https://x", code, "err", headers or {}, io.BytesIO(body.encode()))


def greq(image=True, thinking="off"):
    return Request("sys", "Question?", png() if image else None, {"temperature": 0, "max_output_tokens": 256, "thinking": thinking})


@pytest.fixture
def groq_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "a" * 30)


def test_groq_request_shape_and_reply(groq_key):
    op = Opener()
    reply = GroqAdapter("qwen/qwen3.8-27b", opener=op).answer(greq())
    req, body, timeout = op.calls[0]
    assert req.full_url == "https://api.groq.com/openai/v1/chat/completions"
    assert req.get_header("Authorization") == "Bearer gsk_" + "a" * 30
    assert body["model"] == "qwen/qwen3.8-27b" and body["reasoning_effort"] == "none" and body["max_completion_tokens"] == 256
    user = body["messages"][1]["content"]
    assert user[0] == {"type": "text", "text": "Question?"}
    assert user[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert body["messages"][0] == {"role": "system", "content": "sys"}
    assert timeout > 0
    assert reply.text == "ANSWER: B" and reply.usage == {"in_tokens": 2500, "out_tokens": 7} and reply.raw_status == "ok"


def test_groq_thinking_text_is_removed_and_on_hides_reasoning(groq_key):
    op = Opener({"choices": [{"message": {"content": "<think>maybe ANSWER: C</think>\nANSWER: B"}, "finish_reason": "stop"}], "usage": {}})
    reply = GroqAdapter("m", opener=op).answer(greq(thinking="on"))
    assert reply.text == "ANSWER: B"
    body = op.calls[0][1]
    assert body["reasoning_effort"] == "medium" and body["reasoning_format"] == "hidden"
    cut = Opener({"choices": [{"message": {"content": "<think>still thinking ANSWER: C"}, "finish_reason": "length"}], "usage": {}})
    assert GroqAdapter("m", opener=cut).answer(greq()).text == ""
    assert "reasoning_format" not in Opener().calls and "reasoning_format" not in GroqAdapter("m").build(greq())


def test_groq_no_image_and_length_status(groq_key):
    op = Opener({"choices": [{"message": {"content": "cut"}, "finish_reason": "length"}], "usage": {}})
    reply = GroqAdapter("m", opener=op).answer(greq(image=False))
    assert op.calls[0][1]["messages"][1]["content"] == [{"type": "text", "text": "Question?"}]
    assert reply.raw_status == "length"


def test_groq_missing_key_is_fatal(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(AdapterError) as ei:
        GroqAdapter("m", opener=Opener()).answer(greq())
    assert ei.value.status == 401 and str(ei.value) == KEY_HELP and not is_retryable(ei.value)


@pytest.mark.parametrize("code", [401, 403])
def test_groq_auth_errors_are_fatal(groq_key, code):
    with pytest.raises(AdapterError) as ei:
        GroqAdapter("m", opener=Opener(error=http_error(code, "{}"))).answer(greq())
    assert ei.value.status == code and str(ei.value) == KEY_HELP and not is_retryable(ei.value)


def test_groq_429_per_minute_retryable_with_retry_after(groq_key):
    body = json.dumps({"error": {"message": "Rate limit reached on tokens per minute (TPM)"}})
    with pytest.raises(AdapterError) as ei:
        GroqAdapter("m", opener=Opener(error=http_error(429, body, {"Retry-After": "7"}))).answer(greq())
    assert is_retryable(ei.value) and ei.value.retry_after == 7.0 and not ei.value.quota_exhausted


def test_groq_429_daily_limit_stops(groq_key):
    body = json.dumps({"error": {"message": "Rate limit reached for model on requests per day (RPD): Limit 1000"}})
    with pytest.raises(AdapterError) as ei:
        GroqAdapter("m", opener=Opener(error=http_error(429, body))).answer(greq())
    assert ei.value.quota_exhausted and not is_retryable(ei.value)


def test_groq_5xx_retryable_400_not_and_key_scrubbed(groq_key):
    with pytest.raises(AdapterError) as e5:
        GroqAdapter("m", opener=Opener(error=http_error(503, "overloaded"))).answer(greq())
    assert is_retryable(e5.value)
    leak = json.dumps({"error": {"message": "bad request gsk_" + "a" * 30}})
    with pytest.raises(AdapterError) as e4:
        GroqAdapter("m", opener=Opener(error=http_error(400, leak))).answer(greq())
    assert not is_retryable(e4.value) and "gsk_" not in str(e4.value) and "[hidden]" in str(e4.value)


def test_groq_connection_error_and_deadline(groq_key):
    with pytest.raises(AdapterError) as ei:
        GroqAdapter("m", opener=Opener(error=urllib.error.URLError("no route"))).answer(greq())
    assert ei.value.status is None and is_retryable(ei.value)
    gate = threading.Event()

    def slow(req, timeout):
        gate.wait(5)
        return Resp(b"{}")

    with pytest.raises(AdapterError) as ei:
        GroqAdapter("m", opener=slow, deadline_s=0.2).answer(greq())
    gate.set()
    assert ei.value.status is None and "no reply within" in str(ei.value)


def test_groq_is_registered_and_oversize_image_refused(groq_key):
    assert isinstance(make_adapter("groq", "m"), GroqAdapter)
    with pytest.raises(AdapterError) as ei:
        GroqAdapter("m", opener=Opener()).answer(Request("s", "q", png(3000, 2000), {}))
    assert ei.value.status == 400


# ---------- question selection ----------
def make_items():
    items = []
    qtypes = ["f1_connects", "f1_locked", "f1_swing", "f2_trapped", "f2_way_out", "f5_fs1_exits", "f5_fs2_room"]
    for p in range(8):
        for k, q in enumerate(qtypes):
            items.append({"item_id": f"P{p:04d}-{q}-{k}", "plan_id": f"P{p:04d}", "qtype": q, "family": q[:2].upper(), "pair_id": None,
                          "pair_role": None, "question": f"q {q}", "options": [], "dials": {}})
    for n in range(3):
        for role in ("open", "locked"):
            items.append({"item_id": f"PAIR{n}-{role}", "plan_id": f"PAIR{n}", "qtype": "f2_trapped", "family": "F2", "pair_id": f"PAIR-{n}",
                          "pair_role": role, "question": "q", "options": [], "dials": {}})
    return items


def test_selection_covers_types_and_keeps_pairs_whole_and_is_deterministic():
    items = make_items()
    chosen = select_demo_items(items)
    again = select_demo_items(list(reversed(items)))
    assert [i["item_id"] for i in chosen] == [i["item_id"] for i in again]
    assert len(chosen) == 24
    assert {i["qtype"] for i in chosen} == {i["qtype"] for i in items}
    pairs = {}
    for i in chosen:
        if i["pair_id"]:
            pairs.setdefault(i["pair_id"], set()).add(i["pair_role"])
    assert len(pairs) >= 2 and all(r == {"open", "locked"} for r in pairs.values())
    assert [i["item_id"] for i in chosen] == sorted(i["item_id"] for i in chosen)


def test_selection_takes_all_when_small():
    items = make_items()[:10]
    assert len(select_demo_items(items)) == 10


# ---------- path guard and escaping ----------
def test_safe_file_blocks_traversal(tmp_path):
    root = tmp_path / "out" / "demo"
    (root / "run" / "plans").mkdir(parents=True)
    (root / "run" / "plans" / "a.png").write_bytes(png(10, 10))
    (tmp_path / "secret.txt").write_text("secret")
    (tmp_path / ".env").write_text("KEY=1")
    assert safe_file(root, "run/plans/a.png") is not None
    for bad in ("../../secret.txt", "run/../../../secret.txt", "../../.env", "/etc/passwd", "", "run", "run/plans/missing.png", "a\x00.png"):
        assert safe_file(root, bad) is None
    (root / "link").symlink_to(tmp_path / "secret.txt")
    assert safe_file(root, "link") is None


def test_fragments_escape_untrusted_text():
    item = {"item_id": "P1-x", "plan_id": "P1", "qtype": "f1_swing", "question": EVIL, "image": "plans/P1/plan.png",
            "options": [{"letter": "A", "value": EVIL}, {"letter": "B", "value": ["R1"]}], "answer_letter": "A", "answer_value": EVIL}
    row = {"item_id": "P1-x", "correct": False, "parsed_letter": "B", "parse_status": "ok", "raw_text": EVIL + " ANSWER: B"}
    snap = {"ref": "r", "label": EVIL, "state": "failed", "message": EVIL, "answered": 1}
    html = pages.model_fragment([item], snap, {"P1-x": row}, {}, "run<1>")
    assert "<script>" not in html and "&lt;script&gt;" in html
    cell = {"n": 1, "correct": 0, "acc": 0.0}
    data = {"qtypes": ["f1_swing"], "qtype_labels": {"f1_swing": EVIL}, "n_items": 1, "n_pairs": 0, "models": [
        {"ref": "r", "label": EVIL, "state": "failed", "message": EVIL, "asked": 1, "answered": 1, "overall": cell,
         "per_type": {"f1_swing": cell}, "pairs": {"open": cell, "locked": cell, "whole_pairs": 0, "both_right": 0}}]}
    assert "<script>" not in pages.report_fragment(data)


def test_page_inserts_html_only_through_the_one_helper():
    page = (REPO / "src" / "demo" / "static" / "index.html").read_text(encoding="utf-8")
    assert page.count("innerHTML") == 1 and page.index("function setFragment") < page.index("innerHTML")
    assert "document.write" not in page and "eval(" not in page


# ---------- server, with fake adapters ----------
class ScriptedAdapter(Adapter):
    """MOCK: answers every question with the correct-looking letter A and a reply containing untrusted text."""

    def __init__(self, text=EVIL + "\nANSWER: A"):
        super().__init__("scripted")
        self.text, self.calls = text, 0

    def answer(self, request):
        self.calls += 1
        return Reply(self.text, {"in_tokens": 10, "out_tokens": 5})


@pytest.fixture(scope="module")
def generated_root(tmp_path_factory):
    """One small real generation, shared by the server tests (no model calls)."""
    root = tmp_path_factory.mktemp("repo")
    shutil.copytree(REPO / "config", root / "config")
    app = DemoApp(repo_root=root, sync=True)
    assert app.start_generate(4, 7)[0] == 200 and app.gen["state"] == "done", app.gen
    return root


def fresh_app(generated_root, tmp_path, adapters=None):
    root = tmp_path / "repo"
    shutil.copytree(generated_root, root)
    models = root / "config" / "models.toml"  # no waiting between fake calls in tests
    text = re.sub(r"(?m)^rpm = \d+", "rpm = 60000", models.read_text(encoding="utf-8"))
    models.write_text(re.sub(r"(?m)^tpm_out = \d+", "tpm_out = 100000000", text), encoding="utf-8")
    app = DemoApp(repo_root=root, adapter_factory=(lambda ref: adapters.get(ref)) if adapters is not None else None, sync=True)
    (root / "cache").mkdir(exist_ok=True)
    # load the already generated run into the app, as a finished generate would
    run_id = next((root / "out" / "demo").iterdir()).name
    items = load_items(root / "out" / "demo" / run_id)
    app.items, app.test_items, app.gen = items, select_demo_items(items), {"state": "done", "message": "", "run_id": run_id}
    return app


def serve(app):
    server = make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def call(base, path, body=None, headers=None):
    req = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None,
                                 {"X-Demo": "1", "Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def all_ok_adapters():
    return {ref: ScriptedAdapter() for ref, _ in DEMO_MODELS}


def test_server_binds_localhost_only(generated_root, tmp_path):
    server, base = serve(fresh_app(generated_root, tmp_path))
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.shutdown()


def test_full_flow_generate_test_results_report(generated_root, tmp_path, monkeypatch):
    set_keys(monkeypatch)
    adapters = all_ok_adapters()
    app = fresh_app(generated_root, tmp_path, adapters)
    server, base = serve(app)
    try:
        code, body = call(base, "/api/status")
        st = json.loads(body)
        assert code == 200 and st["generate"]["state"] == "done" and len(st["generate"]["plans"]) >= 4 and not st["all_finished"]
        assert call(base, "/api/test", {"replay_only": False})[0] == 200
        st = json.loads(call(base, "/api/status")[1])
        assert st["all_finished"] and [m["state"] for m in st["models"]] == ["done"] * 3
        assert all(m["answered"] == m["total"] == len(app.test_items) for m in st["models"])
        assert all(a.calls == len(app.test_items) for a in adapters.values())
        # per-model detail: escaped, with thumbnail link, right answer and collapsible reply
        code, html = call(base, "/fragment/model?ref=groq%2Fqwen3.8-27b")
        html = html.decode()
        assert code == 200 and "<script>" not in html and "&lt;script&gt;" in html and "<details open>" in html and "Right answer" in html and "/files/" in html
        assert call(base, "/fragment/model?ref=nope")[0] == 404
        # report
        code, rep = call(base, "/fragment/report")
        rep = rep.decode()
        assert code == 200 and "Overall" in rep and "Minimal pairs" in rep and "Alibaba" in rep and "Meta" in rep and "Mistral" in rep and "<script>" not in rep
        # picture served; traversal refused
        img = st["generate"]["plans"][0]["image"]
        assert call(base, img)[0] == 200
        for bad in ("/files/../../../config/models.toml", "/files/%2e%2e/%2e%2e/config/models.toml", "/files/..%2f..%2f.env", "/files//etc/passwd"):
            assert call(base, bad)[0] == 404
        # results written in the evaluator's format
        res = app.demo_root / app.gen["run_id"] / "results" / "demo-test"
        rows = [json.loads(x) for x in (res / "responses.jsonl").read_text().splitlines()]
        assert len(rows) == 3 * len(app.test_items) and {r["model_ref"] for r in rows} == {r for r, _ in DEMO_MODELS}
        assert (res / "scores.json").exists() and (res / "run_summary.json").exists()
        # second click replays from the cache: no new calls
        before = {k: a.calls for k, a in adapters.items()}
        call(base, "/api/test", {"replay_only": False})
        assert {k: a.calls for k, a in adapters.items()} == before
        assert json.loads(call(base, "/api/status")[1])["all_finished"]
    finally:
        server.shutdown()


def set_keys(monkeypatch):
    for k in ("GROQ_API_KEY", "CLOUDFLARE_API_TOKEN"):
        monkeypatch.setenv(k, "k" * 20)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)


def test_missing_groq_key_fails_only_that_card(generated_root, tmp_path, monkeypatch):
    set_keys(monkeypatch)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    adapters = all_ok_adapters()
    app = fresh_app(generated_root, tmp_path, adapters)
    assert app.start_test(False)[0] == 200
    st = app.status()
    by = {m["ref"]: m for m in st["models"]}
    assert by["groq/qwen3.8-27b"]["state"] == "failed"
    assert by["groq/qwen3.8-27b"]["message"] == "No GROQ_API_KEY yet. A teammate needs a free Groq account; put the key in .env"
    assert adapters["groq/qwen3.8-27b"].calls == 0
    assert by["cloudflare/llama-4-scout"]["state"] == "done" and by["cloudflare/mistral-small-3.1"]["state"] == "done"
    assert st["all_finished"]  # failed counts as finished, so View report appears
    assert "No GROQ_API_KEY yet" in app.report_html()


def test_replay_only_makes_no_calls_and_replays_the_cache(generated_root, tmp_path, monkeypatch):
    set_keys(monkeypatch)
    adapters = all_ok_adapters()
    app = fresh_app(generated_root, tmp_path, adapters)
    # nothing cached yet: replay-only fails every card without calling anything, and without needing keys
    monkeypatch.delenv("GROQ_API_KEY")
    app.start_test(True)
    assert all(a.calls == 0 for a in adapters.values())
    assert [m["state"] for m in app.status()["models"]] == ["failed"] * 3
    assert "replay only" in app.status()["models"][0]["message"].lower()
    # record once, then replay-only gives every answer from the cache
    set_keys(monkeypatch)
    app.start_test(False)
    calls = {k: a.calls for k, a in adapters.items()}
    monkeypatch.delenv("GROQ_API_KEY")
    app.start_test(True)
    st = app.status()
    assert {k: a.calls for k, a in adapters.items()} == calls
    assert [m["state"] for m in st["models"]] == ["done"] * 3 and st["replay_only"]
    assert all(r["from_cache"] for m in app.models for r in m.rows.values())


def test_replay_only_uses_the_committed_samples_cache_on_a_fresh_clone(generated_root, tmp_path, monkeypatch):
    set_keys(monkeypatch)
    adapters = all_ok_adapters()
    app = fresh_app(generated_root, tmp_path, adapters)
    app.start_test(False)  # record once, then move the replies to samples/cache as if they had been committed
    calls = {k: a.calls for k, a in adapters.items()}
    shutil.move(str(app.root / "cache"), str(app.root / "samples" / "cache"))
    for var in ("GROQ_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
        monkeypatch.delenv(var, raising=False)
    app.start_test(True)  # a fresh clone: no cache/ folder and no keys
    st = app.status()
    assert {k: a.calls for k, a in adapters.items()} == calls
    assert [m["state"] for m in st["models"]] == ["done"] * 3
    assert all(r["from_cache"] for m in app.models for r in m.rows.values())
    assert not (app.root / "cache").exists() or not any((app.root / "cache").rglob("*.jsonl"))  # nothing new was written


def test_post_needs_header_and_valid_dials_and_generate_first(generated_root, tmp_path):
    app = fresh_app(generated_root, tmp_path)
    server, base = serve(app)
    try:
        req = urllib.request.Request(base + "/api/test", b"{}", {"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(req)
        assert ei.value.code == 403
        assert call(base, "/api/generate", {"count": 3, "seed": 7})[0] == 400
        assert call(base, "/api/generate", {"count": 99, "seed": 7})[0] == 400
        assert call(base, "/api/generate", {"count": "x"})[0] == 400
        assert call(base, "/", headers={"Host": "evil.example:8765"})[0] == 403
        code, body = call(base, "/")
        assert code == 200 and b"Generate plans" in body and b"Start the test" in body and b"View report" in body
    finally:
        server.shutdown()
    fresh = DemoApp(repo_root=app.root, sync=True)
    assert fresh.start_test(False)[0] == 409


def test_groq_request_too_large_is_a_setup_error_not_a_retry():
    """2026-11-30 smoke test: the free plan allows 1000 output tokens per minute, so max_tokens 4096 is refused every time."""
    from evaluate.adapters.base import is_retryable
    from evaluate.adapters.groq import map_http_error
    body = '{"error": {"message": "Request too large for model `qwen/qwen3.8-27b` on output tokens per minute (OTPM): Limit 1000, Requested 2928."}}'
    err = map_http_error(429, body, None, "qwen/qwen3.8-27b")
    assert not is_retryable(err) and "max_output_tokens" in str(err)


def test_demo_asks_models_to_explain_and_keeps_the_evaluation_prompt():
    """User request 2026-12-01: the demo shows each model's reasoning. Only the demo uses the explain style; the frozen p1 prompt is unchanged."""
    from evaluate import EXPLAIN_PROMPT_VERSION, PROMPT_VERSION
    from evaluate.prompts import FORMAT_LINE, build_request
    item = {"question": "Which door connects R4 to H1?", "options": [{"letter": "A", "value": "D1"}, {"letter": "B", "value": "D2"}]}
    plain = build_request(item, "image", b"png", {})
    explain = build_request(item, "image", b"png", {}, style="explain")
    assert plain.user_text.endswith(FORMAT_LINE) and "explain" not in plain.user_text
    assert "explain how you got the answer" in explain.user_text and explain.user_text.endswith("ANSWER: <letter>")
    assert PROMPT_VERSION == "p1" and EXPLAIN_PROMPT_VERSION != PROMPT_VERSION


def test_model_fragment_shows_reasoning_open_and_flags_answer_only_replies():
    item = {"item_id": "P1-F1-connects-01", "plan_id": "P1", "image": "plans/P1/plan.png", "qtype": "f1_connects", "question": "Q?",
            "options": [{"letter": "A", "value": "D1"}], "answer_letter": "A", "answer_value": "D1"}
    snap = {"label": "M", "ref": "x/m", "state": "done", "message": "", "answered": 1}
    row = {"correct": True, "parsed_letter": "A", "parse_status": "ok", "raw_text": "R4's only door to H1 is D1.\nANSWER: A"}
    html = pages.model_fragment([item], snap, {"P1-F1-connects-01": row}, {}, "run")
    assert "<details open>" in html and "reasoning" in html and "has no reasoning" not in html and 'class="thumb zoom"' in html
    bare = pages.model_fragment([item], snap, {"P1-F1-connects-01": {**row, "raw_text": "ANSWER: A"}}, {}, "run")
    assert "has no reasoning" in bare


def test_art_files_are_served_as_svg_and_nothing_else(generated_root, tmp_path):
    app = fresh_app(generated_root, tmp_path)
    server, base = serve(app)
    try:
        code, body = call(base, "/static/art/hero-plan.svg")
        assert code == 200 and body.startswith(b"<svg")
        with urllib.request.urlopen(base + "/static/art/hero-plan.svg") as r:
            assert r.headers["Content-Type"] == "image/svg+xml"
        for bad in ("/static/art/../index.html", "/static/art/%2e%2e/index.html", "/static/art/missing.svg", "/static/art/", "/static/art//etc/passwd"):
            assert call(base, bad)[0] == 404
    finally:
        server.shutdown()


# ---- hosted mode: the public live demo (2026-12-08) ----

def test_bind_address_is_local_unless_hosted():
    from demo.server import bind_address
    assert bind_address(False, 8765) == ("127.0.0.1", 8765)
    assert bind_address(True, 7860) == ("0.0.0.0", 7860)


def test_hosted_refuses_live_calls_and_reports_replay_only(generated_root, tmp_path, monkeypatch):
    set_keys(monkeypatch)
    adapters = all_ok_adapters()
    app = fresh_app(generated_root, tmp_path, adapters)
    app.hosted = True
    code, obj = app.start_test(False)
    assert code == 403 and "switched off" in obj["error"] and "INSTALL.md" in obj["error"]
    assert all(a.calls == 0 for a in adapters.values())
    st = app.status()
    assert st["hosted"] is True and st["replay_only"] is True and st["repo"].startswith("https://github.com/")


def test_hosted_generation_reuses_an_existing_plan_set(generated_root, tmp_path, monkeypatch):
    import factory.pipeline
    root = tmp_path / "repo"
    shutil.copytree(generated_root, root)

    def must_not_run(*a, **k):
        raise AssertionError("generate_run should not run for a plan set that already exists")
    monkeypatch.setattr(factory.pipeline, "generate_run", must_not_run)
    app = DemoApp(repo_root=root, sync=True, hosted=True)
    assert app.start_generate(4, 7)[0] == 200  # the fixture generated 4 plans with seed 7
    assert app.gen["state"] == "done", app.gen


def test_sessions_are_separate_and_bounded(generated_root, tmp_path):
    from demo.server import SessionPool
    root = tmp_path / "repo"
    shutil.copytree(generated_root, root)
    pool = SessionPool(lambda: DemoApp(repo_root=root, sync=True, hosted=True), limit=2)
    a, b = pool.get("a" * 32), pool.get("b" * 32)
    assert a is not b and pool.get("a" * 32) is a
    assert a.start_generate(4, 7)[0] == 200 and a.status()["generate"]["state"] == "done"
    assert b.status()["generate"]["state"] == "idle"  # another visitor's plans never show up here
    pool.get("c" * 32)  # over the limit: the least recently used idle session (b) is dropped
    assert set(pool.apps) == {"a" * 32, "c" * 32}


def test_hosted_server_keeps_visitors_apart_over_http(generated_root, tmp_path):
    from http.server import ThreadingHTTPServer
    from demo.server import SessionPool, make_handler
    root = tmp_path / "repo"
    shutil.copytree(generated_root, root)
    base = DemoApp(repo_root=root, sync=True, hosted=True)
    pool = SessionPool(lambda: DemoApp(repo_root=root, sync=True, hosted=True))
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(base, pool))  # tests stay on 127.0.0.1
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        sa, sb = {"X-Demo-Session": "a" * 32}, {"X-Demo-Session": "b" * 32}
        assert call(base_url, "/api/generate", {"count": 4, "seed": 7}, sa)[0] == 200
        code, body = call(base_url, "/api/test", {"replay_only": False}, sa)
        assert code == 403 and b"switched off" in body
        status_b = json.loads(urllib.request.urlopen(urllib.request.Request(base_url + "/api/status", headers=sb), timeout=20).read())
        status_a = json.loads(urllib.request.urlopen(urllib.request.Request(base_url + "/api/status", headers=sa), timeout=20).read())
        assert status_a["generate"]["state"] == "done" and status_b["generate"]["state"] == "idle"
        assert status_a["hosted"] is True
    finally:
        server.shutdown()


def test_final_report_route_serves_only_the_committed_report(tmp_path):
    root = tmp_path / "repo"
    shutil.copytree(REPO / "config", root / "config")
    rep = root / "samples" / "s1-abc" / "report"
    (rep / "assets").mkdir(parents=True)
    (rep / "index.html").write_text("<h1>final</h1>")
    Image.new("RGB", (2, 2)).save(rep / "assets" / "a.png")
    (root / "samples" / "s1-abc" / "secret.txt").write_text("no")
    app = DemoApp(repo_root=root, sync=True)
    server, base = serve(app)
    try:
        assert call(base, "/final-report/")[0] == 200 and b"final" in call(base, "/final-report/")[1]
        assert call(base, "/final-report/assets/a.png")[0] == 200
        assert call(base, "/final-report/../secret.txt")[0] == 404
        assert call(base, "/final-report/%2e%2e/secret.txt")[0] == 404
        req = urllib.request.Request(base + "/final-report")
        with urllib.request.urlopen(req, timeout=20) as r:  # follows the redirect to the folder
            assert r.status == 200 and r.url.endswith("/final-report/")
    finally:
        server.shutdown()


def test_page_has_the_hosted_panel_and_sends_the_session_on_every_request():
    page = (REPO / "src" / "demo" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'id="about"' in page and "About this live demo" in page and "What does not work here, exactly" in page
    assert page.count("X-Demo-Session") >= 2 and "{headers: HDR}" in page
    assert "docs/INSTALL.md#step-7" in page and 'href="/final-report/"' in page
