"""Tests for the evaluation runner's parser, cache key, scoring and prompts."""

import json

import pytest

from evaluate import PROMPT_VERSION
from evaluate.cache import Cache, build_record, make_cache_key
from evaluate.config import load_items
from evaluate.parser import parse_reply
from evaluate.prompts import build_request, user_text
from evaluate.scoring import wilson
from evaluate_helpers import make_run


@pytest.mark.parametrize("text,status,raw,expected", [
    ("ANSWER: B", "B", "ok", "ok"),
    ("answer: c", "C", "ok", "ok"),
    ("Reasoning here.\nANSWER: D\n", "D", "ok", "ok"),
    ("**ANSWER: A**", "A", "ok", "ok"),
    ("ANSWER: A\nANSWER: A", "A", "ok", "ok"),
    ("ANSWER: A\nOn reflection ANSWER: B", None, "ok", "unparseable"),
    ("ANSWER: A\nANSWER: C", None, "ok", "unparseable"),
    ("I think it is B.", "B", "ok", "fallback"),
    ("Between A and C, I pick C", "C", "ok", "fallback"),
    ("ANSWER: E", None, "ok", "unparseable"),
    ("", None, "ok", "unparseable"),
    ("Hard to say", None, "ok", "unparseable"),
    ("I'm sorry, but I can't help with that.", None, "ok", "refusal"),
    ("fine", None, "safety", "refusal"),
    ("ANSWER: B because A is wrong", "B", "ok", "ok"),
    ("The answer is B. A door leads to R2.", "B", "ok", "fallback"),
    ("answer: a mistake was made", None, "ok", "unparseable"),
    ("I cannot see the image, but B", "B", "ok", "fallback"),
    ("ANSWER: A", "A", "ok", "ok"),
])
def test_parser_cases(text, status, raw, expected):
    letter, st = parse_reply(text, raw)
    assert (letter, st) == (status, expected)


def test_parser_word_a_is_not_a_letter_inside_words():
    assert parse_reply("Banana and cat", "ok") == (None, "unparseable")


def make_key(**over):
    base = dict(adapter="fake", model_id="m", params={"temperature": 0}, prompt_version="p1", system="s", user_text="u",
                image={"plan_id": "P1", "image_pixel_sha256": "abc"}, renderer_version="r1")
    base.update(over)
    return make_cache_key(**base)


def test_cache_key_is_stable():
    assert make_key() == make_key()
    assert make_key(params={"temperature": 0}) == make_key(params={"temperature": 0})


@pytest.mark.parametrize("over", [
    dict(adapter="x"), dict(model_id="n"), dict(params={"temperature": 1}), dict(prompt_version="p2"), dict(system="t"),
    dict(user_text="v"), dict(image=None), dict(image={"plan_id": "P2", "image_pixel_sha256": "abc"}),
    dict(image={"plan_id": "P1", "image_pixel_sha256": "abd"}), dict(renderer_version="r2"),
])
def test_cache_key_changes_with_each_input(over):
    assert make_key(**over) != make_key()


def test_cache_key_ignores_whole_number_float_difference():
    assert make_key(params={"temperature": 0, "t": [1.0]}) == make_key(params={"temperature": 0.0, "t": [1]})
    assert make_key(params={"temperature": 0.5}) != make_key(params={"temperature": 0})


def test_wilson_known_values():
    lo, hi = wilson(50, 100)
    assert (round(lo, 3), round(hi, 3)) == (0.404, 0.596)
    lo, hi = wilson(0, 10)
    assert lo == 0.0 and round(hi, 3) == 0.278
    lo, hi = wilson(10, 10)
    assert hi == 1.0 and round(lo, 3) == 0.722
    assert wilson(0, 0) == (0.0, 1.0)


def test_cache_skips_corrupt_last_line_and_appends_cleanly(tmp_path):
    p = tmp_path / "c" / "fake" / "m.jsonl"
    c = Cache(p)
    rec = build_record(cache_key="k1", adapter="fake", model_id="m", item_id="i", condition="image", prompt_version="p1",
                       image_pixel_sha256="h", reply_text="ANSWER: A", usage={"in_tokens": 1, "out_tokens": 1}, raw_status="ok",
                       latency_ms=1, attempts=1)
    c.append(rec)
    with open(p, "a") as f:
        f.write('{"cache_key": "k2", "reply_te')  # torn write, no newline
    c2 = Cache(p)
    assert c2.get("k1") and c2.get("k2") is None and c2.skipped_lines == 1
    c2.append({**rec, "cache_key": "k3"})
    c3 = Cache(p)
    assert c3.get("k3") and c3.get("k1")


def test_cache_record_has_only_allowed_fields(tmp_path):
    c = Cache(tmp_path / "x.jsonl")
    rec = build_record(cache_key="k", adapter="a", model_id="m", item_id="i", condition="image", prompt_version="p1",
                       image_pixel_sha256=None, reply_text="t", usage={"in_tokens": 1, "out_tokens": 2}, raw_status="ok",
                       latency_ms=3, attempts=1, headers={"Authorization": "Bearer nope"}, api_key="nope")
    c.append(rec)
    saved = json.loads((tmp_path / "x.jsonl").read_text())
    assert "headers" not in saved and "api_key" not in saved and "nope" not in json.dumps(saved)


def test_prompts_end_with_format_line_and_hide_explanation(tmp_path):
    item = load_items(make_run(tmp_path, 2))[0]
    for cond in ("image", "no_image", "options_only"):
        t = user_text(item, cond)
        assert t.endswith("ANSWER: <letter>")
        assert "SECRET" not in t
    assert "Question 0" not in user_text(item, "options_only")
    assert "No image is provided." in user_text(item, "no_image")
    assert build_request(item, "no_image", b"png", {}).image_png_bytes is None


def test_prompt_text_is_frozen_to_its_version():
    """If this fails you changed prompt wording: bump PROMPT_VERSION and update the expected hash."""
    import hashlib
    item = {"question": "Q?", "options": [{"letter": "A", "value": ["R1", "R2"]}, {"letter": "B", "value": "ALL CLEAR"}]}
    from evaluate.prompts import SYSTEM
    blob = SYSTEM + "".join(user_text(item, c) for c in ("image", "no_image", "options_only"))
    assert (PROMPT_VERSION, hashlib.sha256(blob.encode()).hexdigest()[:16]) == ("p1", EXPECTED_PROMPT_HASH)


EXPECTED_PROMPT_HASH = "b3a0b77cccce50de"
