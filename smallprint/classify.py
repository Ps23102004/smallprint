from __future__ import annotations

import sys
import json
import urllib.request
import urllib.error

from dataclasses import dataclass

from smallprint.taxonomy import TAXONOMY, SEVERITY, PROMPT_TEMPLATE

MAX_CLAUSE_CHARS = 2048
MAX_QUOTE_CHARS = 280
NONE_LABEL = "none"


@dataclass(frozen=True)
class Flag:
    label: str
    severity: str
    quote: str
    clause_text: str
    clause_index: int
    explanation: str = ""


def strip_json_fences(text: str) -> str:
    """Strip a ```json ... ``` (or bare ``` ... ```) markdown fence if present.

    gemma4:e2b-mlx does not reliably honor Ollama's `format: "json"` -- it
    often wraps a correct JSON answer in a markdown code fence. A bare
    json.loads() raises JSONDecodeError on that and the caller must not treat
    the failure as "no answer" (see classify_clause / explain.py).
    """
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.lower().startswith("json"):
            candidate = candidate[4:]
        candidate = candidate.strip()
    return candidate


def _normalise_text(text: str, limit: int) -> str:
    return text[:limit]


def _validate_labels(payload: dict) -> list[str]:
    """Extract a deduped, order-preserving list of valid labels from a payload.

    Multi-label: prefers payload["labels"] (a list). Falls back to a legacy
    singular payload["label"] (a string) for robustness, since a 2B model
    asked for a list can still occasionally regress to the old singular shape.
    Unknown/invalid/"none" entries are dropped rather than corrupting the list.
    """
    raw = payload.get("labels")
    if raw is None:
        single = payload.get("label")
        raw = [single] if single is not None else []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []

    labels: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        label = item.strip()
        if label and label != NONE_LABEL and label in TAXONOMY and label not in labels:
            labels.append(label)
    return labels


def _validate_quote(raw, clause_text: str) -> str:
    if not isinstance(raw, str):
        return _normalise_text(clause_text, MAX_QUOTE_CHARS)
    quote = raw.strip()
    if not quote:
        return _normalise_text(clause_text, MAX_QUOTE_CHARS)
    if len(quote) > MAX_QUOTE_CHARS:
        quote = quote[:MAX_QUOTE_CHARS]
    if quote in clause_text:
        return quote
    return _normalise_text(clause_text, MAX_QUOTE_CHARS)


def _build_flags(payload: dict, clause_text: str, clause_index: int) -> list[Flag]:
    """Build one Flag per label the model returned for this clause.

    A clause emitting two flags (e.g. arbitration_waiver AND
    class_action_waiver from the same sentence) is correct behavior, not a
    bug -- see SPEC.md: false negatives matter more than false positives.
    """
    labels = _validate_labels(payload)
    if not labels:
        return []

    quote = _validate_quote(payload.get("quote"), clause_text)

    return [
        Flag(
            label=label,
            severity=SEVERITY.get(label, "note"),
            quote=quote,
            clause_text=clause_text,
            clause_index=clause_index,
        )
        for label in labels
    ]


def _request_once(model: str, clause_text: str, ollama_url: str, timeout: float) -> str | None:
    payload = {
        "model": model,
        "prompt": PROMPT_TEMPLATE.format(clause_text=clause_text[:MAX_CLAUSE_CHARS]),
        "format": "json",
        "stream": False,
        "options": {"temperature": 0.0},
    }
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{ollama_url}/api/generate",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"smallprint: ollama request failed: {exc}", file=sys.stderr)
        return None

    try:
        parsed = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        print("smallprint: failed to parse ollama response", file=sys.stderr)
        return None

    response_text = parsed.get("response", "")
    if not isinstance(response_text, str):
        return None
    return response_text


def classify_clause(
    clause_text: str,
    clause_index: int,
    model: str = "gemma4:e2b-mlx",
    ollama_url: str = "http://localhost:11434",
    timeout: float = 30.0,
) -> list[Flag] | None:
    """Classify one clause. Returns a list of Flags (possibly empty, meaning
    the model looked at the clause and genuinely found nothing) or None
    (meaning classification FAILED -- network/parse error -- which is a
    different thing from "no flags" and must never be silently treated the
    same way; see classify_all).
    """
    clause_text = clause_text or ""
    response_text = _request_once(model, clause_text, ollama_url, timeout)
    if response_text is None:
        response_text = _request_once(model, clause_text, ollama_url, timeout)
    if response_text is None:
        # _request_once already printed the specific network/decode reason.
        return None

    # gemma4:e2b-mlx does not reliably honor Ollama's `format: "json"` -- it
    # often wraps a correct classification in ```json ... ``` markdown fences.
    # Strip defensively before parsing; a bare json.loads() would raise
    # JSONDecodeError on every fenced response.
    parse_candidate = strip_json_fences(response_text)

    try:
        payload = json.loads(parse_candidate)
    except (json.JSONDecodeError, ValueError):
        try:
            payload = json.loads(response_text)  # last-ditch: try the raw text too
        except (json.JSONDecodeError, ValueError):
            # LOUD on purpose: a parse failure must never silently look like
            # "the model found nothing" (the exact false-negative failure
            # mode SPEC.md calls out as the one that matters most).
            print(
                f"smallprint: could not parse model JSON for clause {clause_index} "
                f"(response: {response_text[:120]!r})",
                file=sys.stderr,
            )
            return None

    if not isinstance(payload, dict):
        print(
            f"smallprint: model response for clause {clause_index} was not a JSON object "
            f"(got {type(payload).__name__})",
            file=sys.stderr,
        )
        return None

    return _build_flags(payload, clause_text, clause_index)


def classify_all(
    clauses,
    model: str = "gemma4:e2b-mlx",
    ollama_url: str = "http://localhost:11434",
    timeout: float = 30.0,
    quiet: bool = False,
) -> list[Flag]:
    results: list[Flag] = []
    failures = 0
    total = len(clauses)
    for index, clause in enumerate(clauses, start=1):
        clause_text = getattr(clause, "text", "") or ""
        flags = classify_clause(clause_text, index, model=model, ollama_url=ollama_url, timeout=timeout)
        if flags is None:
            failures += 1
        else:
            results.extend(flags)
        if not quiet:
            sys.stderr.write(f"Classifying clause {index}/{total}...\r")
            sys.stderr.flush()
    if not quiet:
        sys.stderr.write("\n")
        sys.stderr.flush()
    # Always surfaced, even with --quiet: a failure count silently swallowed
    # by --quiet would reintroduce the exact "looks clean but isn't" risk
    # this warning exists to prevent.
    if failures:
        sys.stderr.write(
            f"smallprint: WARNING: {failures}/{total} clause(s) failed to classify "
            "(network or parse error) and were skipped -- NOT counted as clean. "
            "Re-run, or check that Ollama is reachable.\n"
        )
        sys.stderr.flush()
    return results