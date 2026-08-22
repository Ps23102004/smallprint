"""Smoke test for segment.py, covering the two bugs found and fixed during
integration (see QUALITY-LOG.md): _build_chunks producing duplicate unsplit
chunks, and _refine_boundaries always returning an empty boundary list."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from smallprint.segment import segment


def test_numbered_sections_split_into_distinct_clauses():
    # Note: clause bodies must be long enough that consecutive heading starts
    # are > 60 chars apart, or the architect's "packed enumerated list"
    # heuristic (meant to keep "(a) ... (b) ... (c) ..." as one clause) also
    # collapses short standalone numbered sections -- a known heuristic
    # limitation documented in QUALITY-LOG.md, not something this test chases.
    doc = (
        "1. Term\nThis Agreement shall run for a period of one full year from signing.\n\n"
        "2. Termination\nEither party may terminate this Agreement upon thirty days notice.\n\n"
        "3. Confidentiality\nEach party shall keep all disclosed information strictly confidential.\n"
    )
    clauses = segment(doc)
    assert len(clauses) == 3, f"expected 3 clauses, got {len(clauses)}"
    assert clauses[0].text != clauses[1].text != clauses[2].text
    assert "Term" in clauses[0].text
    assert "Termination" in clauses[1].text
    assert "Confidentiality" in clauses[2].text
    # offsets must be non-overlapping and increasing
    for a, b in zip(clauses, clauses[1:]):
        assert a.end <= b.start


def test_short_fragments_dropped():
    doc = "1. X\nOk.\n\n2. Real Section\nThis is a real clause with enough length to survive.\n"
    clauses = segment(doc)
    assert all(len(c.text) >= 20 for c in clauses)


if __name__ == "__main__":
    test_numbered_sections_split_into_distinct_clauses()
    test_short_fragments_dropped()
    print("segment.py smoke test: PASS")
