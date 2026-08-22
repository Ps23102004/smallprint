"""Tests for classify.py, covering the two things QUALITY-LOG.md and the
quality-fix pass called out: multi-label parsing (a clause can carry more
than one flag) and defensive JSON-fence stripping with loud parse-failure
reporting rather than a silent false negative."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from smallprint.classify import (
    _build_flags,
    _validate_labels,
    strip_json_fences,
)


def test_multi_label_clause_keeps_all_flags():
    # The exact case QUALITY-LOG.md flagged as a defect: a clause combining
    # forced arbitration AND a class-action waiver must not silently drop one.
    payload = {
        "labels": ["arbitration_waiver", "class_action_waiver"],
        "quote": "binding arbitration",
    }
    flags = _build_flags(payload, "binding arbitration, no class action", 1)
    labels = {f.label for f in flags}
    assert labels == {"arbitration_waiver", "class_action_waiver"}, labels


def test_unknown_and_none_labels_are_dropped_not_crashed_on():
    payload = {"labels": ["arbitration_waiver", "none", "not_a_real_label", 42], "quote": "x"}
    labels = _validate_labels(payload)
    assert labels == ["arbitration_waiver"], labels


def test_empty_labels_list_means_no_flags():
    assert _build_flags({"labels": [], "quote": ""}, "clause text", 1) == []


def test_legacy_singular_label_key_still_works():
    # Defensive fallback: a 2B model asked for a list can still regress to
    # the old singular {"label": "..."} shape occasionally.
    payload = {"label": "non_compete", "quote": "x"}
    assert _validate_labels(payload) == ["non_compete"]


def test_strip_json_fences_handles_labelled_and_bare_fences():
    assert strip_json_fences('```json\n{"labels": []}\n```') == '{"labels": []}'
    assert strip_json_fences('```\n{"labels": []}\n```') == '{"labels": []}'
    assert strip_json_fences('{"labels": []}') == '{"labels": []}'


if __name__ == "__main__":
    test_multi_label_clause_keeps_all_flags()
    test_unknown_and_none_labels_are_dropped_not_crashed_on()
    test_empty_labels_list_means_no_flags()
    test_legacy_singular_label_key_still_works()
    test_strip_json_fences_handles_labelled_and_bare_fences()
    print("classify.py smoke test: PASS")
