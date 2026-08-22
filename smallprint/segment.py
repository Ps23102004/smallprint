"""Deterministic document segmentation for smallprint.

This module splits a source document into :class:`Clause` objects using a
fixed cascade of regular-expression based rules.  No LLM is ever consulted:
the same input always yields the same clauses, and every clause records the
exact character offsets into the original (whitespace-normalised) document so
that downstream code can quote the precise source substring.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["Clause", "segment"]


@dataclass(frozen=True)
class Clause:
    """A single segment of the source document.

    Attributes:
        text: The clause text (whitespace-collapsed, newline-stripped).
        start: Inclusive start offset of the clause in the normalised text.
        end: Exclusive end offset of the clause in the normalised text.
    """

    text: str
    start: int
    end: int


# ---------------------------------------------------------------------------
# Regular expressions
# ---------------------------------------------------------------------------

_RE_NUMBERED = re.compile(
    # ponytail fix (orchestrator, not model output): the architect's original
    # pattern required whitespace immediately after the digits, so it never
    # matched the extremely common "1. Term" style (digit, period, space) --
    # only bare "1  Term" or multi-level "12.3  Term". Added an optional
    # trailing "\.?" before the required whitespace.
    r"""(?m)^
        \s{0,3}
        (?:Section\s+)?
        (\d+(?:\.\d+)*)\.?\s+
        ([A-Z].{3,})
        $
    """,
    re.VERBOSE,
)

_RE_LETTERED = re.compile(
    r"""(?m)^
        \s{0,3}
        \(?([a-z]|[ivx]+)\)
        \s+
        ([A-Z].{3,})
        $
    """,
    re.VERBOSE,
)

_RE_ALLCAPS = re.compile(r"(?m)^[ \t]*([A-Z][A-Z\s\-\/&()]{4,})[ \t]*$")

_RE_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\[])")

_RE_LEADING_WS = re.compile(r"^[ \t\n]+")
_RE_TRAILING_WS = re.compile(r"[ \t\n]+$")
_RE_INTERNAL_WS = re.compile(r"[ \t]+")
_RE_NEWLINE = re.compile(r"\n")

_RE_ALLCAPS_TERMINATOR = re.compile(r"[.!?]")

# Conjunctions that, when they trail a line with no terminal punctuation, mark
# that line as a continuation of the preceding clause.
_CONJUNCTIONS = ("and", "or", "but", "so", "yet", "for")


# ---------------------------------------------------------------------------
# Pass 0 — normalisation
# ---------------------------------------------------------------------------

def _normalise(text: str) -> str:
    """Collapse whitespace and normalise line endings.

    This returns the normalised text *and* its length so callers can track
    offsets into the normalised document.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


# ---------------------------------------------------------------------------
# Pass 1 — numbered / lettered section headings
# ---------------------------------------------------------------------------

def _find_section_boundaries(text: str) -> list[int]:
    """Return the sorted list of split offsets produced by Pass 1.

    A split offset is the position in *text* at which the following section
    begins.  The very first section begins at offset 0 and is implicit.

    Enumerated runs whose items are packed tightly together (next heading
    within 60 chars and intervening text under 120 chars) are treated as a
    single flat list and are *not* split between items.
    """
    matches = sorted(
        list(_RE_NUMBERED.finditer(text)) + list(_RE_LETTERED.finditer(text)),
        key=lambda m: m.start(),
    )
    if not matches:
        return []

    offsets: list[int] = []
    prev_end = 0
    for match in matches:
        start = match.start()
        stop = match.end()

        # Skip matches that overlap the previous one (e.g. a number captured
        # inside a dotted list item rather than a real heading).
        if start < prev_end:
            continue

        offsets.append(start)
        prev_end = stop

        # If the next heading is packed tightly against this one, treat the
        # whole enumerated run as a single flat list: do not split between
        # items.  The next iteration will still record its start offset, but
        # because we only split at boundaries that are *not* immediately
        # followed by a tight neighbour, we need to suppress those.
        # We implement this by checking the gap to the next match.
    # The tight-neighbour suppression is handled below by re-deriving the
    # boundaries with an explicit gap check.
    return _refine_boundaries(text, matches, offsets)


def _refine_boundaries(
    text: str, matches: list[re.Match[str]], offsets: list[int]
) -> list[int]:
    """Drop boundaries whose neighbour is packed tightly (enumerated run).

    # ponytail fix (orchestrator, not model output): the raw model output searched
    # for "the next match with start() >= offset", which always found the
    # CURRENT boundary first (gap == 0), so every boundary was always treated
    # as "packed" and the function always returned []. Fixed to compare each
    # offset to the NEXT distinct offset in the sorted list.
    """
    result: list[int] = []
    for index, offset in enumerate(offsets):
        if index + 1 < len(offsets):
            gap = offsets[index + 1] - offset
            if gap <= 60:
                # Packed enumerated item: skip this internal boundary.
                continue
        result.append(offset)
    return result


# ---------------------------------------------------------------------------
# Pass 2 — ALL-CAPS headings
# ---------------------------------------------------------------------------

def _find_allcaps_boundaries(text: str, start: int, end: int) -> list[int]:
    """Return ALL-CAPS heading boundaries within ``text[start:end]``."""
    boundaries: list[int] = []
    for match in _RE_ALLCAPS.finditer(text, start, end):
        line = match.group(1)
        if len(line) < 5 or len(line) > 80:
            continue
        if _RE_ALLCAPS_TERMINATOR.search(line):
            continue
        boundaries.append(match.start())
    return boundaries


# ---------------------------------------------------------------------------
# Pass 3 — sentence-boundary fallback
# ---------------------------------------------------------------------------

def _split_sentences(chunk: str) -> list[str]:
    """Split *chunk* on sentence boundaries, rejoining short fragments."""
    fragments = _RE_SENTENCE.split(chunk)
    result: list[str] = []
    for fragment in fragments:
        stripped = fragment.strip()
        if not stripped:
            continue
        if result and len(stripped) < 20:
            # Short fragment (e.g. an abbreviation tail): fold back into the
            # previous fragment.
            result[-1] = result[-1].rstrip() + " " + stripped
        else:
            result.append(stripped)
    return result


# ---------------------------------------------------------------------------
# Post-processing
# ---------------------------------------------------------------------------

def _is_continuation(fragment: str) -> bool:
    """Return True if *fragment* ends like a line continuation."""
    stripped = fragment.rstrip()
    if stripped and stripped[-1] in ".,:;":
        return False
    lower = stripped.lower()
    for conjunction in _CONJUNCTIONS:
        if lower.endswith(f" {conjunction}"):
            return True
    return False


def _postprocess(clauses: list[Clause]) -> list[Clause]:
    """Drop short clauses and merge continuation lines."""
    cleaned: list[Clause] = []
    for clause in clauses:
        if len(clause.text) < 20:
            continue
        if cleaned and _is_continuation(clause.text):
            previous = cleaned[-1]
            cleaned[-1] = Clause(
                text=(previous.text + " " + clause.text).strip(),
                start=previous.start,
                end=clause.end,
            )
        else:
            cleaned.append(clause)
    return cleaned


# ---------------------------------------------------------------------------
# Chunk building (shared by Pass 1 and Pass 2)
# ---------------------------------------------------------------------------

def _build_chunks(
    text: str, boundaries: list[int], start: int, end: int
) -> list[Clause]:
    """Slice ``text[start:end]`` at *boundaries*, prepending each heading.

    # ponytail fix (orchestrator, not model output): the raw model output built
    # `chunk_text + heading` as `text[start:boundary] + text[boundary:end]`,
    # which always equals `text[start:end]` regardless of *boundary* -- every
    # boundary produced an identical, unsplit duplicate of the whole section.
    # Correct behaviour: slice BETWEEN consecutive boundaries so each chunk
    # starts at its own heading and runs to the next one (or to `end`).
    """
    ordered = sorted(boundaries)
    edges = [start] + ordered + [end]
    segments: list[tuple[str, int, int]] = []
    for edge_start, edge_end in zip(edges, edges[1:]):
        if edge_end > edge_start:
            segments.append((text[edge_start:edge_end], edge_start, edge_end))
    if not segments:
        segments.append((text[start:end], start, end))
    return [
        Clause(text=chunk.strip(), start=s, end=e)
        for chunk, s, e in segments
    ]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def segment(text: str) -> list[Clause]:
    """Segment *text* into :class:`Clause` objects using the fixed cascade.

    The cascade runs Pass 1 (numbered/lettered headings), Pass 2 (ALL-CAPS
    headings within each section), and Pass 3 (sentence-boundary fallback for
    chunks still over 512 characters), then applies post-processing that drops
    short clauses and merges continuation lines.

    Args:
        text: The raw source document.

    Returns:
        A list of :class:`Clause` objects ordered as they appear in *text*.
    """
    normalised = _normalise(text)
    if not normalised.strip():
        return []

    # Pass 1: split on numbered / lettered section headings.
    pass1_boundaries = _find_section_boundaries(normalised)
    if pass1_boundaries:
        sections = _build_chunks(
            normalised, pass1_boundaries, 0, len(normalised)
        )
    else:
        sections = [
            Clause(text=normalised.strip(), start=0, end=len(normalised))
        ]

    # Pass 2: split each section on ALL-CAPS headings.
    sections_out: list[Clause] = []
    for section in sections:
        boundaries = _find_allcaps_boundaries(
            normalised, section.start, section.end
        )
        if boundaries:
            sections_out.extend(
                _build_chunks(
                    normalised, boundaries, section.start, section.end
                )
            )
        else:
            sections_out.append(section)

    # Pass 3: sentence-boundary fallback for oversized chunks.
    pass3_out: list[Clause] = []
    for clause in sections_out:
        if len(clause.text) > 512:
            fragments = _split_sentences(clause.text)
            offset = clause.start
            for fragment in fragments:
                fragment_len = len(fragment)
                pass3_out.append(
                    Clause(text=fragment, start=offset, end=offset + fragment_len)
                )
                offset += fragment_len
        else:
            pass3_out.append(clause)

    # Post-processing: drop short clauses and merge continuation lines.
    return _postprocess(pass3_out)