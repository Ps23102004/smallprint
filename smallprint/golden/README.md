# Golden set

Hand-labelled clauses used two ways:

1. **Product test suite** (`tests/test_classify.py`) — every entry must classify correctly for a release to be considered correct.
2. **Model benchmark** (`smallprint.benchmark`) — the same corpus, run against any local Ollama model, scored on precision/recall/F1 per label plus a severity-weighted false-negative rate (the headline metric — missing a critical clause matters more than an extra flag).

## Provenance

Clauses are **not** copied verbatim from any single copyrighted document. Each entry is representative boilerplate language, written to match the common patterns found across public contract categories named in its `source` field (SaaS terms of service, residential leases, employment/freelance agreements, loan agreements, gym memberships). This keeps the corpus redistributable and avoids reproducing any one company's or template author's exact copyrighted text.

## Schema

One JSON object per line in `clauses.jsonl`:

```json
{
  "id": "arbitration-001",
  "source": "representative SaaS ToS pattern (common industry boilerplate)",
  "text": "...",
  "expected_label": "arbitration_waiver",
  "expected_severity": "critical",
  "notes": "..."
}
```

`expected_label` is `"none"` for deliberate negatives (benign clauses). Negatives matter as much as positives: without them a classifier that flags everything would score perfectly on recall while being useless.

## Labelling

v1 corpus (38 clauses: ~28 positive across all 14 taxonomy labels, 10 negatives) was labelled by the project builder in a single pass — not the two-reviewer process described in SPEC.md for the production-scale (200+) corpus. Treat v1 as a functional smoke-test / bootstrap set, not a statistically rigorous benchmark. Expanding it with a second labeller and more real-world sourced examples is the natural next step before relying on the benchmark numbers for model selection in production.
