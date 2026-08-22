# QUALITY-LOG

Every deviation between a model's raw output (preserved verbatim in `raw/`) and what
ended up in `smallprint/`. This log **is** the quality measurement for this exercise —
see the final report for the per-model ratings it feeds into.

## Architect — qwen3.8:27b-mlx (`raw/01-architecture-qwen38.md`)

- No code changes (it's a design doc), but its own `RE_NUMBERED` regex spec had a bug
  that propagated into the implementer's code (see segment.py below). Architecture-level
  bug, not an implementer error.

## segment.py — ornith:1.5-35b-a3b-gguf

Two attempts were needed; both raw artifacts are kept.

1. **`raw/02-segment-ornith35b-attempt1-FAILED-truncated.py`** — first call (no `think:false`,
   default temperature) never emitted code. It reasoned in circles for the entire 32,768-token
   context window ("Wait, there's an issue... Let me reconsider...") and was hard-truncated by
   Ollama (`"truncated": 1`) after 1117s. Zero usable output. Kept as-is per instructions.
2. **`raw/02-segment-ornith35b.py`** — retry with `think:false` + `temperature:0.0` succeeded in
   79s. Real, mostly-correct code, but still wrapped in a ```` ```python ```` fence despite an
   explicit "no markdown fences" instruction.

Bugs fixed in `smallprint/segment.py` (both in the raw retry output, not attempt 1):

- **`_build_chunks` duplicated instead of splitting.** For every boundary it computed
  `text[start:boundary] + text[boundary:end]`, which algebraically equals `text[start:end]`
  regardless of which boundary is used — so N boundaries produced N identical, unsplit copies
  of the whole section instead of N actual pieces. Fixed to slice *between* consecutive
  boundaries.
- **`_refine_boundaries` always returned `[]`.** It searched for "the next match with
  `start() >= offset`", which matches the current boundary itself first (gap = 0), so every
  boundary was always judged "too close to its neighbour" and dropped. The function could
  never return a non-empty list, for any input. Fixed to compare each offset to the *next
  distinct* offset in the sorted list.
- **Architect-level bug, not the implementer's**: `_RE_NUMBERED` required whitespace
  immediately after the digits (`\d+(?:\.\d+)*\s+`), so it never matched the single most common
  contract heading style, `"1. Term"` (digit, period, space) — only bare `"1  Term"` or
  multi-level `"12.3  Term"`. Added an optional `\.?` before the required whitespace. This
  bug was already present in the architect's own regex in `raw/01-architecture-qwen38.md`;
  ornith implemented it faithfully.

Net effect of these three bugs together: **the raw segment.py would have returned 1 giant
unsplit clause for any numbered-section document — completely non-functional for the
product's core use case.** Verified after the fix: a 14-section synthetic lease correctly
segments into 15 clean clauses (title + 14 sections).

## classify.py — ornith:1.5-35b-a3b-gguf

`raw/02-classify-ornith35b.py`, 79s (shared model load with segment.py), no truncation
issue this time. Clean structurally-correct code (still fence-wrapped). One spec deviation
kept as-is (not "fixed", just noted): the spec asked for a retry specifically on inner-JSON
parse failure; the raw code only retries on network/outer-envelope failure, not on a
malformed classification JSON. Not patched, since it's a minor recall loss rather than a
crash — flagged here for transparency.

One fix applied post-Phase-4 verification (see below): **fence-stripping before
`json.loads()`**, discovered because `gemma4:e2b-mlx` does not reliably honor Ollama's
`format: "json"` and often wraps a correct classification in ```` ```json ... ``` ````. The
raw code's bare `json.loads()` raised `JSONDecodeError` on every fenced response and
silently treated the clause as unclassified (`label = "none"`) — exactly the false-negative
failure mode SPEC.md calls out as the one that matters most. This was the dominant cause of
a near-total miss rate in the first Phase-4 run (1 flag found out of 9 planted red-flag
clauses); after the fix, 7/7 distinct clause types were caught in the same document.

## extract.py — muse-glimmer:30b-mlx

`raw/02-extract-museglimmer.py`. Clean on the first attempt: correct on all three formats,
matched the spec's error-message text verbatim, no markdown fences, no bugs found. Used
unmodified (only the mechanical docstring pass from gemma4:e4b-mlx was applied on top —
see Phase 3 below).

## cli.py — muse-glimmer:30b-mlx

`raw/02-cli-museglimmer.py`. Structurally right shape, argparse surface matches spec, but
three real bugs, all fixed:

- **`explain()`'s return value was discarded.** `Flag` is a frozen dataclass; `explain()`
  (correctly, per its own raw implementation from ornith:1.5-9b-mlx) returns a *new* Flag
  via `dataclasses.replace()` rather than mutating in place. The raw cli.py called
  `explain(f, ...)` in a loop and threw the result away, so no explanation was ever attached
  to any flag. Fixed by reassigning `flags = [explain(f, ...) for f in flags]`.
- **Passed an unsupported `quiet=` kwarg to `explain()`.** `explain()`'s real signature has
  no such parameter; this would raise `TypeError` at runtime. Removed.
- **Treated `Flag` (a dataclass) as a dict.** `f.get("confidence", 0)`, `f.get("severity")`,
  `f.get("label")` — dataclasses have no `.get()` method; this would raise `AttributeError`
  on the very first filter check. Switched to attribute access (`f.confidence`, etc.),
  consistent with how `report.py` (written by the *same model*, same session) correctly
  accessed `Flag` fields — an internal inconsistency between two files from one model.
- **`render_terminal()`'s return value was discarded.** `report.py` spec's this function to
  *return* a string; the raw cli.py called it for its side effect and printed nothing. This
  meant the tool's default invocation (no `--json`/`--html`) produced **zero output** — the
  primary usage path was silently broken. Fixed with `print(render_terminal(...))`.

## report.py — muse-glimmer:30b-mlx

`raw/02-report-museglimmer.py`. Clean: proper `html.escape()` on all document-derived
content, disclaimer always renders (including the zero-flags case), severity color-coding,
no bugs found. Used unmodified.

## taxonomy.py — ornith:1.5-9b-mlx

Two attempts, both discarded; hand-written for integration.

1. **`raw/02-taxonomy-ornith9b-attempt1-FAILED-jsonwrapped-crashbug.py`** — the model wrapped
   its entire answer in a JSON tool-call envelope (`{"reasoning": ..., "action": "write_file",
   "args": {"path": ..., "content": "<python as a string>"}}`) instead of raw Python. The
   Python *inside* the `content` string was also fatally broken: `PROMPT_TEMPLATE` ended with
   `'{"label": ...}'.format(clause_text=clause_text, )` — a module-level `.format()` call
   referencing an undefined name `clause_text`, which would raise `NameError` on import,
   before even reaching the malformed-format-string `KeyError` the literal JSON braces would
   also have triggered. Additionally the severity table used only `critical`/`caution`, never
   `note`, despite the model's own visible chain-of-thought agonizing over this exact point
   and failing to resolve it.
2. **`raw/02-taxonomy-ornith9b.py`** — retry with an explicit "no JSON wrapping" instruction
   fixed the envelope problem and the crash bug, and this time used all three severity tiers.
   But it introduced a **cross-module incompatibility**: `PROMPT_TEMPLATE` required both
   `{labels}` and `{clause_text}` placeholders, while `classify.py` (written independently by
   a different model, per the architect's module split) only ever calls
   `.format(clause_text=...)`. Calling the real classifier with this template would raise
   `KeyError: 'labels'` on every single clause.

`smallprint/taxonomy.py` was hand-written by the orchestrator: kept attempt 2's 14
label/description pairs (verbatim from SPEC.md) and its improved severity judgment (adjusted
slightly — `liquidated_damages` and `fee_shifting` set to `note`, matching the spec's own
"minor" framing), but replaced `PROMPT_TEMPLATE` with a single self-contained string (built
from `TAXONOMY` so it can't drift) that only needs `{clause_text}`, matching what
`classify.py` actually calls.

## explain.py — ornith:1.5-9b-mlx

`raw/02-explain-ornith9b.py`. The best output of the whole exercise from this model: correct
use of `dataclasses.replace()` for the frozen `Flag`, all 14 skeletons present, both
guard-rails (unfilled-placeholder regex, blocklist phrase check) implemented exactly as
spec'd, `CAVEAT` always appended in code (never passed through the model). Used unmodified
apart from stripping the response's leading commentary sentence and code fence. One
non-blocking observation from Phase-4 output: the guard-rails catch the *dangerous* failure
modes (advice-giving language, unfilled slots) but not stylistic redundancy — one filled
explanation contained the aside "The caveat is claims arising from Landlord's own
negligence.", the model narrating its own template-filling rather than just filling it. Not
a safety issue (didn't match the blocklist), left as-is.

## benchmark.py — ornith:1.5-9b-mlx

`raw/02-benchmark-ornith9b.py` — the worst "successful" (non-crashing-to-generate) output of
the exercise. It runs and produces plausible-looking Markdown, which makes it more dangerous
than an obvious failure. Not patched — rewritten from the architect's spec instead. Bugs:

- **The core metric is conceptually wrong.** `run_benchmark` used a single flat
  `dict[label, count]`, incrementing on both predicted and expected labels into the *same*
  counter, instead of separate TP/FP/FN dicts. `format_report` then set
  `tp = fp = fn = results.get(label, 0)` — all three read from the identical value. Since
  `tp == fp == fn` always, precision and recall come out to 0.5 for every label that appears
  at all, regardless of actual accuracy. The precision/recall table is meaningless by
  construction, not just buggy at the edges.
- **Guaranteed `ValueError` crash.** The weighted-FNR line did
  `for label, tp, fn in results.items()` — unpacking 3 values from a `dict[str, int]`'s
  `.items()`, which yields 2-tuples. Crashes before printing anything.
  the code path.
- **Guaranteed `AttributeError`/`KeyError` crashes in `main()`.** `run_benchmark(..., timeout=
  args.timeout)` references `args.timeout`, but no `--timeout` argument was ever added to the
  parser. Separately, `--check` reads `results["weighted_fnr"]`, a key `run_benchmark` never
  sets (it's only a local variable inside `format_report`).
- **Dead, redundant import guard.** The exact same `from smallprint.classify import
  classify_clause` / `from smallprint.taxonomy import ...` pair appears once unconditionally
  at module top, then again inside a `try/except ImportError` right below it — the second
  block can never execute differently from the first, since the first import already crashes
  the module before the try block is reached if the package isn't importable.

`smallprint/benchmark.py` was rewritten by the orchestrator directly from the architect's
Section 7.3 spec (real per-label TP/FP/FN dicts, correct weighted-FNR formula, working CLI).

## Phase 3 (mechanical) — gemma4:e4b-mlx and gemma4:12b-mlx

- `gemma4:e4b-mlx` on `extract.py` (docstrings + type hints): fast (104 tok/s), preserved
  every function signature and all logic exactly (verified: identical `def` set before/after),
  added clean Google-style docstrings, correctly obeyed the "no markdown fences" instruction
  this time. Best format-compliance of any model in the whole exercise.
- `gemma4:12b-mlx` on the README: honest, on-spec prose, boundaries section correctly placed
  near the top and not softened. One cosmetic slip: used LaTeX `$\rightarrow$` for an arrow in
  plain Markdown (stripped to `->` during integration) — the only edit made to this file.

## Segmentation heuristic — known limitation, not "fixed"

The architect's "packed enumerated run" rule (collapse a run of numbered items into one
clause when consecutive headings are <60 chars apart, meant to keep `"(a) ... (b) ...
(c) ..."` together) uses only inter-heading character distance. It cannot distinguish that
case from genuinely short standalone numbered *sections* (e.g. `"9. Notices\nAll notices in
writing.\n\n10. Waiver\n..."`), which get incorrectly merged too. Confirmed directly: a
synthetic 3-section test with short bodies collapsed to 2 clauses; the same structure with
realistic paragraph-length bodies (and the real 14-clause test lease used for Phase 4)
segmented correctly every time. This is a design-level tradeoff inherent to a
character-distance heuristic, documented in `smallprint/tests/test_segment.py`, not patched.
