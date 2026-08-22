"""Tests for explain.py's template-fill mechanism -- the fix for the
"incoherent explanations" defect: an unfillable slot must shrink the sentence,
never leak fallback text like "unclear from the text" into the prose."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from smallprint.explain import (
    EXPLANATION_SEGMENTS,
    _clean_slot_value,
    _render,
    _required_keys,
)


def test_filler_values_are_treated_as_missing():
    for junk in ["unclear from the text", "As Stated In The Clause", "n/a", "  ", "None"]:
        assert _clean_slot_value(junk) is None, junk


def test_real_value_survives_cleaning():
    assert _clean_slot_value("binding arbitration.") == "binding arbitration"


def test_render_with_zero_slots_is_still_a_full_grammatical_sentence():
    text = _render("late_fee_escalation", {})
    assert text == "This clause imposes escalating late fees or penalties."
    assert "unclear" not in text.lower()
    assert "{" not in text and "}" not in text


def test_render_drops_only_the_unfilled_segment():
    # "escalation"/"trigger" pair missing -> that whole segment is dropped,
    # not rendered with one half filled and the other a dangling fragment.
    text = _render("late_fee_escalation", {"fee": "$75", "what": "rent"})
    assert text == "This clause imposes escalating late fees or penalties. It charges $75 on rent."
    assert "unclear" not in text.lower()


def test_render_includes_fully_filled_segments():
    text = _render(
        "late_fee_escalation",
        {"fee": "$75", "what": "rent", "escalation": "$25 per day", "trigger": "rent remains unpaid"},
    )
    assert "It charges $75 on rent." in text
    assert "That increases to $25 per day after rent remains unpaid." in text


def test_every_label_has_a_grammatical_base_sentence():
    # Every skeleton must survive with zero slots filled -- no stray
    # placeholders, no dangling connective words.
    for label, segments in EXPLANATION_SEGMENTS.items():
        text = _render(label, {})
        assert text, label
        assert text.endswith("."), (label, text)
        assert "{" not in text and "}" not in text, (label, text)
        assert not text.rstrip(".").endswith((" a", " an", " the", " to", " for", " by", " with")), (
            label,
            text,
        )


def test_required_keys_never_include_caveat():
    # The caveat is fixed, code-authored disclaimer text (CAVEAT); the model
    # must never be asked to write it itself.
    for label in EXPLANATION_SEGMENTS:
        assert "caveat" not in _required_keys(label)


if __name__ == "__main__":
    test_filler_values_are_treated_as_missing()
    test_real_value_survives_cleaning()
    test_render_with_zero_slots_is_still_a_full_grammatical_sentence()
    test_render_drops_only_the_unfilled_segment()
    test_render_includes_fully_filled_segments()
    test_every_label_has_a_grammatical_base_sentence()
    test_required_keys_never_include_caveat()
    print("explain.py smoke test: PASS")
