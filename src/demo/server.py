"""The demo page's server: serves one page on this computer only and runs generate and test jobs in the background.

What this does: listens on 127.0.0.1:8765 (never on other network addresses), serves the page, a JSON status the page polls once a second, small HTML pieces for a model's results and the report, and the plan pictures under out/demo/. "Generate plans" calls the factory's generate_run with the default settings but a small plan count and a seed from the page. "Start the test" asks three models the same small question set in parallel threads (see testrun.py).
What it reads: config/default.toml, config/models.toml, the cache, .env keys (never printed or sent to the page), and files under out/demo/ for pictures.
What it writes: the generated run under out/demo/<run_id>/, the test results under out/demo/<run_id>/results/demo-test/, and new cache lines when a model is really called.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from demo import pages
from demo.reportdata import QTYPE_LABEL, QTYPE_ORDER, build_report
from demo.select import select_demo_items
from demo.testrun import ModelState, run_model, write_results
from evaluate.config import ModelConfig, load_env, load_items, load_models

HOST, PORT = "127.0.0.1", 8765
ROOT = Path(__file__).resolve().parents[2]
PAGE = Path(__file__).resolve().parent / "static" / "index.html"
ART_ROOT = PAGE.parent / "art"  # the page's illustrations (scripts/make_demo_art.py); only .svg files directly under here are served
# Three vendors (decision 2026-11-30): Alibaba on Groq, Meta on this computer, Mistral on Cloudflare. Gemma stays out of the cards.
DEMO_MODELS = (("groq/qwen3.8-27b", "Qwen 3.8 27B (Alibaba, on Groq)"), ("cloudflare/llama-4-scout", "Llama 4 Scout 17B (Meta, on Cloudflare)"),
               ("cloudflare/mistral-small-3.1", "Mistral Small 3.1 24B (Mistral, on Cloudflare)"))
MIN_PLANS, MAX_PLANS, DEFAULT_PLANS, DEFAULT_SEED = 4, 24, 16, 7  # 16, not 8: below about 16 plans the factory's balance gates drop F1 connects and locked questions
MAX_BODY = 4096


def safe_file(demo_root: Path, rel: str) -> Path | None:
    """The file under demo_root named by rel, or None for anything outside it (.., absolute paths, symlinks out, missing)."""
    if not rel or "\x00" in rel or rel.startswith(("/", "\\")):
        return None
    try:
        root = demo_root.resolve()
        path = (root / rel).resolve()
        path.relative_to(root)
    except (ValueError, OSError):
        return None
    return path if path.is_file() else None


class DemoApp:
    """All the page's state. The HTTP handler only calls into this."""

    def __init__(self, repo_root: Path = ROOT, models_path: Path | None = None, adapter_factory=None, sync: bool = False):
        self.root = repo_root
        self.demo_root = repo_root / "out" / "demo"
        self.cache_root = repo_root / "cache"
        self.saved_root = repo_root / "samples" / "cache"  # committed answers, so "replay only" works on a fresh clone with no keys
        self.configs = load_models(models_path or repo_root / "config" / "models.toml")
        self.adapter_factory = adapter_factory  # tests pass fake adapters: ref -> adapter or None
        self.sync = sync  # tests run jobs in the calling thread
        self.lock = threading.Lock()
        self.gen = {"state": "idle", "message": "", "run_id": None}
        self.items: list[dict] = []
        self.test_items: list[dict] = []
        self.models = [ModelState(ref, label) for ref, label in DEMO_MODELS]
        self.testing = False
        self.replay_only = False
        self.threads: list[threading.Thread] = []

    # ---- generate ----
    def start_generate(self, count: int, seed: int) -> tuple[int, dict]:
        if not (MIN_PLANS <= count <= MAX_PLANS):
            return 400, {"error": f"Plans must be between {MIN_PLANS} and {MAX_PLANS}."}
        with self.lock:
            if self.gen["state"] == "generating" or self.testing:
                return 409, {"error": "Busy: wait for the current job to finish."}
            self.gen = {"state": "generating", "message": "", "run_id": None}
        self._spawn(self._generate, count, seed)
        return 200, {"ok": True}

    def _generate(self, count: int, seed: int) -> None:
        try:
            from factory.config import Config
            from factory.pipeline import generate_run
            raw = tomllib.loads((self.root / "config" / "default.toml").read_text(encoding="utf-8"))
            raw["count"], raw["seed"] = count, seed
            summary = generate_run(Config.model_validate(raw), self.demo_root, raw)
            run_dir = self.demo_root / summary["run_id"]
            items = load_items(run_dir)
            chosen = select_demo_items(items)
            with self.lock:
                self.items, self.test_items = items, chosen
                self.gen = {"state": "done", "message": "", "run_id": summary["run_id"]}
                self.models = [ModelState(ref, label) for ref, label in DEMO_MODELS]
        except Exception as exc:  # shown on the page; never a traceback with paths or keys
            from evaluate.util import scrub
            with self.lock:
                self.gen = {"state": "failed", "message": scrub(f"Could not generate: {type(exc).__name__}: {exc}")[:300], "run_id": None}

    # ---- test ----
    def start_test(self, replay_only: bool) -> tuple[int, dict]:
        with self.lock:
            if self.gen["state"] != "done":
                return 409, {"error": "Generate plans first."}
            if self.testing or self.gen["state"] == "generating":
                return 409, {"error": "A test is already running."}
            self.testing, self.replay_only = True, bool(replay_only)
            for m in self.models:
                m.reset(len(self.test_items))
        self._spawn(self._test)
        return 200, {"ok": True}

    def _test(self) -> None:
        run_dir = self.demo_root / self.gen["run_id"]
        threads = []
        for m in self.models:
            cfg: ModelConfig = self.configs[m.ref]
            adapter = self.adapter_factory(m.ref) if self.adapter_factory else None
            t = threading.Thread(target=run_model, args=(cfg, self.test_items, run_dir, self.cache_root, self.replay_only, m, adapter, self.saved_root), daemon=True)
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        try:
            write_results(run_dir, self.test_items, self.models, self.replay_only)
        finally:
            with self.lock:
                self.testing = False

    def _spawn(self, fn, *args) -> None:
        if self.sync:
            fn(*args)
            return
        t = threading.Thread(target=fn, args=args, daemon=True)
        self.threads.append(t)
        t.start()

    # ---- read side ----
    def status(self) -> dict:
        with self.lock:
            gen, items, run_id = dict(self.gen), list(self.items), self.gen.get("run_id")
            by_plan: dict[str, list[dict]] = {}
            for it in items:
                by_plan.setdefault(it["plan_id"], []).append(it)
            if run_id:
                gen["plans"] = [plan_card(run_id, p, its) for p, its in sorted(by_plan.items())]
                gen["n_items"], gen["n_test"] = len(items), len(self.test_items)
                gen["missing_types"] = [q for q in QTYPE_ORDER if q not in {i["qtype"] for i in items}]
            testing = self.testing
        ids = [i["item_id"] for i in self.test_items]
        img = {i["item_id"]: f"/files/{run_id}/{i['image']}" for i in self.test_items}
        models = []
        for m in self.models:
            s = m.snapshot()
            s["current_img"] = img.get(s["current_item"]) if s["state"] == "testing" else None
            models.append(s)
        finished = bool(ids) and all(s["state"] in ("done", "failed") for s in models) and not testing
        return {"generate": gen, "models": models, "testing": testing, "all_finished": finished, "replay_only": self.replay_only,
                "limits": {"min": MIN_PLANS, "max": MAX_PLANS, "default": DEFAULT_PLANS, "seed": DEFAULT_SEED}}

    def model_html(self, ref: str) -> str | None:
        m = next((m for m in self.models if m.ref == ref), None)
        if m is None:
            return None
        with m.lock:
            rows, errors = dict(m.rows), dict(m.errors)
        return pages.model_fragment(self.test_items, m.snapshot(), rows, errors, self.gen.get("run_id") or "")

    def report_html(self) -> str:
        models = []
        for m in self.models:
            with m.lock:
                models.append({"ref": m.ref, "label": m.label, "state": m.state, "message": m.message, "rows": dict(m.rows)})
        return pages.report_fragment(build_report(self.test_items, models))


def plan_card(run_id: str, plan_id: str, items: list[dict]) -> dict:
    """One plan's card: `questions` has one question of each type the plan has (first by item ID within the type), in the fixed type order;
    `all_questions` has every question. Each entry is {"type", "label", "text"}."""
    def entry(it: dict) -> dict:
        return {"type": it["qtype"], "label": QTYPE_LABEL.get(it["qtype"], it["qtype"]), "text": it["question"]}

    ordered = sorted(items, key=lambda i: i["item_id"])
    present = {i["qtype"] for i in ordered}
    firsts = [next(i for i in ordered if i["qtype"] == q) for q in [*QTYPE_ORDER, *sorted(present - set(QTYPE_ORDER))] if q in present]
    return {"plan_id": plan_id, "image": f"/files/{run_id}/{ordered[0]['image']}", "questions": [entry(i) for i in firsts],
            "all_questions": [entry(i) for i in ordered]}


def make_handler(app: DemoApp):
    allowed_hosts = {f"{HOST}:{PORT}", f"localhost:{PORT}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "PRFDemo"

        def log_message(self, *args):  # quiet: nothing sensitive is logged
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj) -> None:
            self._send(code, json.dumps(obj).encode())

        def _host_ok(self) -> bool:
            host = self.headers.get("Host", "")
            return host in allowed_hosts or (app.sync and host.startswith(("127.0.0.1:", "localhost:")))  # tests use a free port

        def do_GET(self):
            if not self._host_ok():
                return self._json(403, {"error": "Forbidden host"})
            url = urlparse(self.path)
            if url.path == "/":
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/status":
                return self._json(200, app.status())
            if url.path == "/fragment/model":
                html = app.model_html(parse_qs(url.query).get("ref", [""])[0])
                if html is None:
                    return self._json(404, {"error": "No such model"})
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if url.path == "/fragment/report":
                return self._send(200, app.report_html().encode(), "text/html; charset=utf-8")
            if url.path.startswith("/static/art/"):
                path = safe_file(ART_ROOT, unquote(url.path[len("/static/art/"):]))
                if path is None or path.suffix.lower() != ".svg":
                    return self._json(404, {"error": "Not found"})
                return self._send(200, path.read_bytes(), "image/svg+xml")
            if url.path.startswith("/files/"):
                path = safe_file(app.demo_root, unquote(url.path[len("/files/"):]))
                if path is None or path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                    return self._json(404, {"error": "Not found"})
                return self._send(200, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            return self._json(404, {"error": "Not found"})

        def do_POST(self):
            if not self._host_ok():
                return self._json(403, {"error": "Forbidden host"})
            if self.headers.get("X-Demo") != "1":  # a page from another site cannot add this header
                return self._json(403, {"error": "Missing X-Demo header"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(min(n, MAX_BODY)) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, json.JSONDecodeError):
                return self._json(400, {"error": "Bad request body"})
            path = urlparse(self.path).path
            if path == "/api/generate":
                try:
                    count, seed = int(body.get("count", DEFAULT_PLANS)), int(body.get("seed", DEFAULT_SEED))
                except (TypeError, ValueError, OverflowError):  # OverflowError: JSON allows Infinity
                    return self._json(400, {"error": "count and seed must be whole numbers"})
                code, obj = app.start_generate(count, seed)
            elif path == "/api/test":
                code, obj = app.start_test(bool(body.get("replay_only", False)))
            else:
                code, obj = 404, {"error": "Not found"}
            self._json(code, obj)

    return Handler


def make_server(app: DemoApp, port: int = PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((HOST, port), make_handler(app))  # HOST is fixed: never 0.0.0.0


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(prog="demo", description="Start the demo page on http://127.0.0.1:8765 (this computer only).").parse_args(argv)
    load_env()
    app = DemoApp()
    server = make_server(app)
    print(f"Demo page: http://{HOST}:{PORT}  (press Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped")
    return 0
