"""Tests for the label alphabet and the label-uniqueness gate."""

from factory.ids import GRID_LETTERS, PATTERNS, check_labels, kind_of, natural_key


def test_every_label_has_exactly_one_kind():
    for s, k in [("R1", "room"), ("H1", "corridor"), ("D12", "door"), ("E2", "exit"), ("M3", "dimension"),
                 ("FS2", "rule"), ("C", "grid_letter"), ("3", "grid_number")]:
        assert kind_of(s) == k


def test_non_alphabet_labels_rejected():
    for s in ["R0", "R01", "r1", "FS5", "D", "I", "O", "E", "5", "RR1", "Room1"]:
        assert kind_of(s) is None


def test_grid_letters_avoid_prefixes_and_lookalikes():
    assert not set(GRID_LETTERS) & set("DEHMRIO")
    assert len(PATTERNS) == 8


def test_gate_passes_clean_sheet():
    items = [("R1", (0, 0, 20, 12)), ("R2", (50, 0, 70, 12)), ("D1", (0, 40, 20, 52)), ("A", None), ("A", None)]
    assert check_labels(items) == []


def test_gate_rejects_duplicates_bad_labels_and_overlap():
    assert any("2 times" in p for p in check_labels([("R1", None), ("R1", None)]))
    assert any("alphabet" in p for p in check_labels([("X1", None)]))
    assert any("overlap" in p for p in check_labels([("R1", (0, 0, 20, 12)), ("D1", (21, 0, 40, 12))]))
    assert any("off the sheet" in p for p in check_labels([("R1", (-5, 0, 20, 12))], (100, 100)))


def test_natural_key():
    assert sorted(["D10", "D2", "D1"], key=natural_key) == ["D1", "D2", "D10"]
