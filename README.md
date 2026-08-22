# smallprint

A local-first CLI tool to identify and explain concerning clauses in contracts.

**Disclaimer: This tool is not a lawyer.** `smallprint` explains what a clause says and why it commonly matters. It **never** advises whether to sign a contract. It never predicts enforceability or outcomes (enforceability varies by state/country—e.g., non-competes are void in California but capped elsewhere). Every report states plainly that it is NOT legal advice. The tool does not claim completeness; it surfaces known patterns and cannot prove nothing was missed. A clean report does not mean a safe contract. Unusual clauses warrant a real lawyer.

## Overview

`smallprint` allows you to review contracts (leases, employment agreements, freelance contracts, loan terms, gym memberships, terms of service, etc.) entirely on your machine. Paste or drop a document and get concerning clauses flagged and explained in plain English.

- **Privacy:** No account, no upload, no API key. The document never leaves your laptop.
- **Local Execution:** Runs on a local Ollama model (default: `gemma4:e2b-mlx`, a 2B model).

### Why local models?
Classification into a fixed, small taxonomy is a task where small models excel. By breaking a document into many small, independent calls, the tool remains cheap and fast to run locally. Short, single-clause inputs sidestep the long-context weaknesses of smaller models. `smallprint` explicitly avoids attempting deep legal reasoning.

## Why this doesn't already exist

Cloud tools structurally can't win this category: nobody pastes their employment
contract or lease into a website, so the market has stayed closed to SaaS. ToS;DR
covers *websites'* terms of service via crowdsourcing — it does not, and cannot,
cover the specific lease or offer letter you personally are about to sign. That's
the gap. It only becomes buildable once inference is small enough to run locally,
which it now is.

## Architecture
1. **Document** -> **Segment**: Deterministic regex/heuristics (no LLM).
2. **Classify**: 2B model, fixed 14-label taxonomy, JSON output.
3. **Explain**: 2B model fills a human-written template (cannot invent legal claims).
4. **Report**: Final output generation.

## Installation

Install from the repository root:
```bash
pip install -e .
```

**Requirements:**
- A running local Ollama server ([ollama.com](https://ollama.com)).
- A pulled model (e.g., `ollama pull gemma4:e2b-mlx` or any compatible small model).
- **Optional:** `pip install pypdf` for PDF support. (DOCX and TXT require no extra dependency; the tool degrades to plain text if `pypdf` is missing).

## Usage

```bash
smallprint contract.pdf
smallprint contract.docx --json > flags.json
cat contract.txt | smallprint --html report.html
smallprint - --severity critical
smallprint agreement.pdf --labels auto_renewal,termination_asymmetry
```

## Taxonomy
The tool classifies clauses into the following 14 labels:
- auto_renewal
- arbitration_waiver
- class_action_waiver
- unilateral_change
- non_compete
- ip_assignment
- indemnification
- liquidated_damages
- termination_asymmetry
- personal_guarantee
- data_rights
- late_fee_escalation
- right_of_entry
- fee_shifting

## Development & Benchmarking

### The Golden Set
The project includes a hand-labelled corpus of real clauses located at `smallprint/golden/clauses.jsonl`. This serves as both the product's test suite and a benchmark harness for comparing different local models on the classification task.

**Benchmark a model:**
```bash
python -m smallprint.benchmark --model MODEL_NAME
```

**Run tests:**
```bash
pytest
```

## Measured results

On the 39-clause hand-labelled golden set, `gemma4:e2b-mlx` scores **recall 1.000
across all 14 labels** — no missed clause, in any run — for a **severity-weighted
false-negative rate of 0.000**. Precision measures **0.78–0.81**, improved from
~0.64 by tightening two over-firing label definitions, with zero recall loss.
20/20 tests pass.

Precision is given as a range deliberately. The judge is a 2B model scored on 39
items, so the figure moves a few points between runs; repeated runs have produced
0.784 and 0.806 on identical inputs. Recall and the severity-weighted FNR have
been stable at 1.000 and 0.000 across every run — those are the numbers to trust,
and they are the ones that matter here, since a missed arbitration clause is a
real harm while an over-flagged one costs thirty seconds of reading.

## Limitations

- The 39-clause golden set is, in the project's own words, a "smoke-test / bootstrap
  set, not a statistically rigorous benchmark" — a good sanity check, not a
  large-scale accuracy study.
- Numbers above are for `gemma4:e2b-mlx` specifically; other local models will score
  differently.
- The segmentation heuristic can merge short, consecutive numbered *sections* the
  same way it merges packed enumerated lists (a character-distance tradeoff,
  documented in `smallprint/tests/test_segment.py`).
- Not a lawyer. `smallprint` explains what a clause says and why it commonly
  matters; it never advises whether to sign, never predicts enforceability or
  outcomes, and never claims completeness. **A clean report does not mean a safe
  contract.** Unusual clauses warrant a real lawyer.

## License

MIT — see [LICENSE](LICENSE).