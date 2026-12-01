"""The parser's "value" step: a reply that names the option's value (ANSWER: D4) instead of its letter."""

import pytest

from evaluate.parser import parse_reply

IDS = [{"letter": "A", "value": "D2"}, {"letter": "B", "value": "D3"}, {"letter": "C", "value": "D4"}, {"letter": "D", "value": "D1"}]
SETS = [{"letter": "A", "value": ["R5", "R6"]}, {"letter": "B", "value": ["R1"]}, {"letter": "C", "value": "ALL CLEAR"},
        {"letter": "D", "value": ["R1", "R3", "R4"]}]


def test_value_instead_of_letter_maps_to_that_options_letter():
    assert parse_reply("ANSWER: D4", "ok", "ABCD", IDS) == ("C", "value")  # the 2026-11-30 Mistral case
    assert parse_reply("ANSWER: d4", "stop", "ABCD", IDS) == ("C", "value")
    assert parse_reply("reasoning...\n**ANSWER:** `D4`.", "ok", "ABCD", IDS) == ("C", "value")
    assert parse_reply("ANSWER:   D1  ", "ok", "ABCD", IDS) == ("D", "value")


def test_without_options_the_old_behaviour_is_unchanged():
    assert parse_reply("ANSWER: D4", "ok", "ABCD") == (None, "unparseable")


@pytest.mark.parametrize("reply,letter", [("ANSWER: R6, R5", "A"), ("ANSWER: r5 and r6", "A"), ("ANSWER: R1", "B"),
                                           ("ANSWER: all clear", "C"), ("ANSWER: ALL CLEAR.", "C"), ("ANSWER: R4, R1, R3", "D")])
def test_sets_in_any_order_and_all_clear(reply, letter):
    assert parse_reply(reply, "ok", "ABCD", SETS) == (letter, "value")


def test_a_partial_or_wrong_set_is_not_mapped():
    assert parse_reply("ANSWER: R5", "ok", "ABCD", SETS) == (None, "unparseable")
    assert parse_reply("ANSWER: R1, R3", "ok", "ABCD", SETS) == (None, "unparseable")


def test_a_letter_always_wins_over_a_value():
    assert parse_reply("ANSWER: B", "ok", "ABCD", IDS) == ("B", "ok")
    assert parse_reply("ANSWER: D", "ok", "ABCD", IDS) == ("D", "ok")  # D is a letter, and D1/D2... are values that start with D


def test_two_matching_options_are_never_mapped():
    dup = [{"letter": "A", "value": "R5"}, {"letter": "B", "value": ["R5"]}, {"letter": "C", "value": "R2"}, {"letter": "D", "value": "R3"}]
    assert parse_reply("ANSWER: R5", "ok", "ABCD", dup) == (None, "unparseable")


def test_two_different_values_or_a_value_inside_prose_are_not_mapped():
    assert parse_reply("ANSWER: D4\nANSWER: D3", "ok", "ABCD", IDS) == (None, "unparseable")
    assert parse_reply("ANSWER: it is probably D4 but not sure", "ok", "ABCD", IDS) == (None, "unparseable")
    assert parse_reply("The door D4 looks right.", "ok", "ABCD", IDS) == (None, "unparseable")


def test_value_never_overrides_a_cut_off_reply_or_a_refusal():
    assert parse_reply("ANSWER: D4", "length", "ABCD", IDS) == (None, "unparseable")
    assert parse_reply("ANSWER: D4", "refusal", "ABCD", IDS) == (None, "refusal")


def test_value_beats_a_stray_letter_in_the_reasoning():
    assert parse_reply("I think B looks odd.\nANSWER: D4", "ok", "ABCD", IDS) == ("C", "value")
