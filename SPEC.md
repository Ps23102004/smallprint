# smallprint — spec

**Read the contract you're about to sign. Entirely on your machine.**

Paste or drop any contract — lease, employment agreement, freelance contract, loan
terms, gym membership, terms of service — and get every concerning clause flagged
and explained in plain English. No account, no upload, no API key. The document
never leaves the laptop.

## Why this doesn't exist yet

Cloud tools can't win this. Nobody pastes their employment contract or lease into a
website, so the market is structurally closed to SaaS. It only becomes buildable when
inference is small enough to run locally — which it now is.

ToS;DR covers *websites'* terms via crowdsourcing. It does not cover the contract
you personally are about to sign. That's the gap.

## Why a 2B model is the right engine (not a compromise)

The task shape fits what small models are genuinely good at:

- **Classification into a FIXED taxonomy**, not open-ended generation. The model picks
  from ~14 known labels. It never invents a category.
- **Many small independent calls** — one per clause, 40 to 300 clauses per document.
  At 131 tok/s and zero marginal cost this is trivial locally; at frontier-API prices
  it would cost real money per document, and the latency would be worse.
- **Short inputs.** One clause at a time, not a 40-page document. Sidesteps the
  long-context weakness of small models entirely.

Deep legal reasoning is explicitly NOT attempted. See Boundaries.

## Architecture

```
document → segment (deterministic) → classify (2B) → explain (2B, templated) → report
```

**Segmentation is deterministic, not LLM.** Numbered sections, headings, and sentence
boundaries via regex/heuristics. Never spend a model call on something a regex does
reliably — and a mis-segmented clause corrupts every downstream call.

**Classification is constrained.** Each clause goes to the model with the taxonomy and
`format: json`, returning `{labels, quote}` — `labels` is a list, since one clause can
legitimately match more than one category (e.g. forced arbitration plus a class-action
waiver in the same sentence), and false negatives matter more than false positives here.
A fixed label set is the single most important design decision: it's what makes a 2B
reliable here. (v1 also requested a "confidence" field; dropped after v1 measurement
showed the model always returned 1.0 for it — a constant is not a calibrated signal.)

**Explanation is templated + filled.** Each flag type has a human-written explanation
skeleton; the model fills in the specifics from the clause. Prevents the model from
inventing legal claims — the risky failure mode.

## Red-flag taxonomy (v1)

| Label | What it catches |
|---|---|
| `auto_renewal` | Renews automatically; short or buried cancellation window |
| `arbitration_waiver` | Forced arbitration; you give up court |
| `class_action_waiver` | Cannot join a class action |
| `unilateral_change` | They can change terms without your consent |
| `non_compete` | Restricts where you can work after leaving |
| `ip_assignment` | They own what you create — check the scope |
| `indemnification` | You cover THEIR legal costs |
| `liquidated_damages` | Fixed penalty if you breach |
| `termination_asymmetry` | They can exit easily; you cannot |
| `personal_guarantee` | Your personal assets back a business obligation |
| `data_rights` | Broad licence over your data or content |
| `late_fee_escalation` | Compounding penalties or default interest |
| `right_of_entry` | Landlord entry with little or no notice |
| `fee_shifting` | Loser pays legal costs — usually you |

Severity: `critical` / `caution` / `note`. Assigned by the taxonomy, NOT by the model —
severity is a legal-domain judgement encoded once by a human, not re-derived per document.

## Boundaries (enforced in the product, not just documented)

- Explains what a clause says and why it commonly matters. **Never advises whether to sign.**
- Never predicts outcomes, enforceability, or jurisdiction-specific validity — enforceability
  varies by state and country (e.g. non-competes are void in California, capped elsewhere).
- Every report states plainly that it is not legal advice and flags that unusual clauses
  warrant a lawyer.
- Never claims completeness. It surfaces known patterns; it cannot prove nothing was missed.
  Say so, rather than implying a clean report means a safe contract.

## Deliverables

- CLI: `smallprint contract.pdf` → terminal report
- `--json` for scripting, `--html` for a shareable local report
- Local web UI (single file, no server round-trip beyond localhost)
- PDF/DOCX/TXT/paste input

## The golden set — doubles as the model benchmark

A hand-labelled corpus of real clauses with expected labels, drawn from public
contracts (GitHub ToS, standard residential leases, common employment templates).
Ships as the product's test suite AND as the evaluation harness: every local model
runs the same clause-classification task, scored on precision/recall per label.

Product correctness and model ranking come from the same artifact.

**False negatives matter more than false positives here.** A missed arbitration
waiver is a real harm; an over-flagged clause costs thirty seconds of reading.
Score and tune accordingly.
