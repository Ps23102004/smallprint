"""smallprint.benchmark — score a local model's clause classification against the golden set.

Doubles as (a) the product's model-benchmark harness and (b) part of the test suite.

Multi-label: `classify_clause` returns a LIST of Flags per clause (a clause can
legitimately carry more than one red flag). The golden set's `expected_label` is a
single label per entry (or "none"), so scoring compares a PREDICTION SET against a
GOLD SET per clause, per label -- not single-label equality. A clause where the model
predicts {arbitration_waiver, class_action_waiver} against a gold set of
{arbitration_waiver} scores a true positive on arbitration_waiver and a false positive
on class_action_waiver, not a wholesale miss.

`classify_clause` returning None (network/parse failure, distinct from "found nothing")
is counted separately as an error, never silently folded into the accuracy numbers.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict

from smallprint.classify import classify_clause
from smallprint.taxonomy import SEVERITY, TAXONOMY

SEVERITY_WEIGHT = {"critical": 5.0, "caution": 2.0, "note": 1.0}
NONE_LABEL = "none"
DEFAULT_THRESHOLD = 0.05
ALL_LABELS = list(TAXONOMY.keys())


def load_golden(path: str) -> list[dict]:
    """Read the golden-set JSONL file, one clause object per line."""
    entries: list[dict] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    return entries


def score_clause(predicted: set, expected: set, tp: dict, fp: dict, fn: dict) -> None:
    """Accumulate per-label TP/FP/FN for one clause's (predicted, gold) label sets."""
    for label in ALL_LABELS:
        in_pred = label in predicted
        in_exp = label in expected
        if in_pred and in_exp:
            tp[label] += 1
        elif in_pred and not in_exp:
            fp[label] += 1
        elif in_exp and not in_pred:
            fn[label] += 1
        # else: true negative for this label, not counted (standard for P/R/F1)


def run_benchmark(
    golden: list[dict],
    model: str,
    ollama_url: str = "http://localhost:11434",
    timeout: float = 30.0,
) -> dict:
    """Classify every golden clause and accumulate per-label TP/FP/FN counts."""
    tp: dict = defaultdict(int)
    fp: dict = defaultdict(int)
    fn: dict = defaultdict(int)
    errors = 0

    for entry in golden:
        flags = classify_clause(entry["text"], 0, model=model, ollama_url=ollama_url, timeout=timeout)
        expected_label = entry["expected_label"]
        expected = set() if expected_label == NONE_LABEL else {expected_label}

        if flags is None:
            # Classification FAILED (network/parse error) -- not the same thing as
            # "the model looked and found nothing". Counted separately; still scored
            # as zero predictions so a real failure shows up as recall loss too, but
            # `errors` makes clear it's not necessarily a model-accuracy signal.
            errors += 1
            predicted: set = set()
        else:
            predicted = {f.label for f in flags}

        score_clause(predicted, expected, tp, fp, fn)

    return {
        "tp": dict(tp),
        "fp": dict(fp),
        "fn": dict(fn),
        "errors": errors,
        "model": model,
        "n": len(golden),
    }


def format_report(results: dict) -> str:
    """Render per-label precision/recall/F1 plus a micro-averaged overall score and
    the severity-weighted false-negative rate (the headline metric per SPEC.md: a
    missed critical clause matters more than an extra flag)."""
    tp, fp, fn = results["tp"], results["fp"], results["fn"]
    lines: list[str] = []
    lines.append(f"# Benchmark: {results.get('model', 'unknown')} ({results.get('n', 0)} clauses)")
    if results.get("errors"):
        lines.append(f"Classification errors (network/parse failures, excluded from scoring intent but counted as misses): {results['errors']}")
    lines.append("")
    lines.append("| Label | TP | FP | FN | Precision | Recall | F1 | Weight |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")

    weighted_tp_num = 0.0
    weighted_denom = 0.0
    total_tp = total_fp = total_fn = 0

    for label in ALL_LABELS:
        t, f_p, f_n = tp.get(label, 0), fp.get(label, 0), fn.get(label, 0)
        precision = t / (t + f_p) if (t + f_p) else 0.0
        recall = t / (t + f_n) if (t + f_n) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        weight = SEVERITY_WEIGHT.get(SEVERITY.get(label, "note"), 1.0)

        weighted_tp_num += t * weight
        weighted_denom += (t + f_n) * weight
        total_tp += t
        total_fp += f_p
        total_fn += f_n

        lines.append(f"| {label} | {t} | {f_p} | {f_n} | {precision:.3f} | {recall:.3f} | {f1:.3f} | {weight:g} |")

    overall_precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) else 0.0
    overall_recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) else 0.0
    overall_f1 = (
        2 * overall_precision * overall_recall / (overall_precision + overall_recall)
        if (overall_precision + overall_recall)
        else 0.0
    )
    weighted_fnr = 1.0 - (weighted_tp_num / weighted_denom) if weighted_denom else 0.0

    lines.append("")
    lines.append(
        f"Overall (micro-averaged): precision {overall_precision:.3f}, "
        f"recall {overall_recall:.3f}, F1 {overall_f1:.3f}"
    )
    check = "PASS" if weighted_fnr < DEFAULT_THRESHOLD else "FAIL"
    lines.append(f"Severity-weighted FNR: {weighted_fnr:.3f} (target < {DEFAULT_THRESHOLD}) [{check}]")
    results["weighted_fnr"] = weighted_fnr
    results["overall_precision"] = overall_precision
    results["overall_recall"] = overall_recall
    results["overall_f1"] = overall_f1
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Score a local Ollama model's clause-classification accuracy against the golden set."
    )
    parser.add_argument("--model", required=True)
    parser.add_argument("--golden", default="smallprint/golden/clauses.jsonl")
    parser.add_argument("--ollama-url", default="http://localhost:11434", dest="ollama_url")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--output")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--weighted-fnr-threshold", type=float, default=DEFAULT_THRESHOLD, dest="threshold")
    args = parser.parse_args()

    golden = load_golden(args.golden)
    results = run_benchmark(golden, args.model, ollama_url=args.ollama_url, timeout=args.timeout)
    report = format_report(results)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(report)
    else:
        print(report)

    if args.check and results["weighted_fnr"] > args.threshold:
        sys.stderr.write(f"Weighted FNR {results['weighted_fnr']:.3f} exceeds threshold {args.threshold}.\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
