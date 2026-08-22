"""Tests for benchmark.py's scoring math -- the fix for the "fabricated
metrics" defect: TP/FP/FN must be independent counters (not the same counter
read three ways), and multi-label predictions must be scored as a prediction
set against a gold set, not single-label equality."""
import sys
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from smallprint.benchmark import score_clause, format_report


def _fresh_counters():
    return defaultdict(int), defaultdict(int), defaultdict(int)


def test_exact_match_is_a_true_positive_only():
    tp, fp, fn = _fresh_counters()
    score_clause({"arbitration_waiver"}, {"arbitration_waiver"}, tp, fp, fn)
    assert tp["arbitration_waiver"] == 1
    assert fp["arbitration_waiver"] == 0
    assert fn["arbitration_waiver"] == 0


def test_multi_label_prediction_scores_partial_credit_not_a_wholesale_miss():
    # The exact scenario the defect describes: gold has one label, the model
    # correctly finds it AND a second, real, co-occurring label. That extra
    # label is a false positive on itself, not a false negative on the first.
    tp, fp, fn = _fresh_counters()
    score_clause(
        predicted={"arbitration_waiver", "class_action_waiver"},
        expected={"arbitration_waiver"},
        tp=tp,
        fp=fp,
        fn=fn,
    )
    assert tp["arbitration_waiver"] == 1
    assert fp["class_action_waiver"] == 1
    assert fn == {}


def test_missed_label_is_a_false_negative():
    tp, fp, fn = _fresh_counters()
    score_clause(predicted=set(), expected={"non_compete"}, tp=tp, fp=fp, fn=fn)
    assert fn["non_compete"] == 1
    assert tp == {}
    assert fp == {}


def test_negative_clause_with_no_predictions_scores_nothing():
    tp, fp, fn = _fresh_counters()
    score_clause(predicted=set(), expected=set(), tp=tp, fp=fp, fn=fn)
    assert tp == {} and fp == {} and fn == {}


def test_tp_fp_fn_are_independent_counters_not_one_value_three_ways():
    # This is the literal bug QUALITY-LOG.md describes for the raw model
    # output: tp == fp == fn always, because all three read the same dict.
    tp, fp, fn = _fresh_counters()
    score_clause({"arbitration_waiver"}, {"arbitration_waiver"}, tp, fp, fn)
    score_clause({"non_compete"}, set(), tp, fp, fn)  # false positive
    score_clause(set(), {"indemnification"}, tp, fp, fn)  # false negative
    assert dict(tp) == {"arbitration_waiver": 1}
    assert dict(fp) == {"non_compete": 1}
    assert dict(fn) == {"indemnification": 1}
    # precisely the bug: these must NOT all be equal
    assert not (tp == fp == fn)


def test_format_report_produces_real_precision_recall_not_always_half():
    tp, fp, fn = _fresh_counters()
    for _ in range(4):
        score_clause({"arbitration_waiver"}, {"arbitration_waiver"}, tp, fp, fn)  # 4 correct
    results = {"tp": dict(tp), "fp": dict(fp), "fn": dict(fn), "errors": 0, "model": "test", "n": 4}
    report = format_report(results)
    assert "arbitration_waiver | 4 | 0 | 0 | 1.000 | 1.000 | 1.000" in report
    assert results["overall_precision"] == 1.0
    assert results["overall_recall"] == 1.0


if __name__ == "__main__":
    test_exact_match_is_a_true_positive_only()
    test_multi_label_prediction_scores_partial_credit_not_a_wholesale_miss()
    test_missed_label_is_a_false_negative()
    test_negative_clause_with_no_predictions_scores_nothing()
    test_tp_fp_fn_are_independent_counters_not_one_value_three_ways()
    test_format_report_produces_real_precision_recall_not_always_half()
    print("benchmark.py smoke test: PASS")
