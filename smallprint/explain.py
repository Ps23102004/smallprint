import re
import json
import sys
import dataclasses
import urllib.request

from smallprint.taxonomy import TAXONOMY
from smallprint.classify import Flag, strip_json_fences

CAVEAT: str = (
    "This is a plain-language explanation, not legal advice. "
    "Consult a qualified attorney for jurisdiction-specific guidance."
)

# Each label maps to an ordered list of (required_keys, template) segments.
# `required_keys == ()` marks the BASE segment: hand-written, needs nothing
# from the model, and is always included -- it alone is a correct (if
# generic) sentence. Every other segment is only appended if ALL of its
# required placeholders were actually filled from the clause; otherwise it is
# dropped whole, never partially rendered with a leftover placeholder or a
# filler string like "unclear from the text" spliced into the prose. This is
# the fix for the incoherent-explanation defect: previously the model filled
# an entire free-text paragraph and any unfillable slot leaked its literal
# fallback phrase into the middle of a sentence. Now the model only ever
# supplies short JSON field values, and code -- never the model -- decides
# sentence structure, so a missing fact can only shrink the sentence, never
# break its grammar.
EXPLANATION_SEGMENTS: dict[str, list[tuple[tuple[str, ...], str]]] = {
    "auto_renewal": [
        ((), "This agreement includes an automatic renewal clause."),
        (("renewal_terms",), " It renews {renewal_terms}."),
        (("cancellation_terms",), " You can avoid renewal by {cancellation_terms}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "arbitration_waiver": [
        ((), "This clause requires disputes to go through arbitration rather than court."),
        (("mechanism",), " Specifically, disputes must be resolved through {mechanism}."),
        (("alternative",), " This replaces {alternative}."),
        (("consequence",), " In practice, this means {consequence}."),
    ],
    "class_action_waiver": [
        ((), "This clause blocks you from joining a class action."),
        (("mechanism",), " Disputes must instead be handled {mechanism}."),
        (("alternative",), " This replaces {alternative}."),
        (("consequence",), " In practice, this means {consequence}."),
    ],
    "unilateral_change": [
        ((), "This clause lets the other party change the agreement's terms without your separate consent."),
        (("party",), " Specifically, {party} may change the terms."),
        (("notice_terms",), " Changes take effect {notice_terms}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "non_compete": [
        ((), "This clause restricts where or for whom you can work after leaving."),
        (("prohibited_activity",), " It prohibits {prohibited_activity}."),
        (("duration",), " This restriction lasts for {duration}."),
        (("geographic_scope",), " It applies within {geographic_scope}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "ip_assignment": [
        ((), "This clause assigns ownership of intellectual property you create to the other party."),
        (("what",), " Specifically, it assigns {what}."),
        (("assignee",), " Ownership goes to {assignee}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "indemnification": [
        ((), "This clause makes you responsible for covering the other party's legal costs in some circumstances."),
        (("obligation",), " Specifically, you must {obligation}."),
        (("what",), " This covers {what}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "liquidated_damages": [
        ((), "This clause sets a fixed penalty amount if you breach the agreement."),
        (("amount",), " The amount is {amount}."),
        (("breach_type",), " This applies to {breach_type}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "termination_asymmetry": [
        ((), "This clause lets one party exit the agreement more easily than the other."),
        (("party", "notice_terms"), " {party} can terminate {notice_terms}."),
        (("other_notice_terms",), " The other side can only terminate {other_notice_terms}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "personal_guarantee": [
        ((), "This clause makes you personally liable for a business obligation."),
        (("obligation",), " Specifically, you are personally liable for {obligation}."),
        (("limit",), " Up to {limit}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "data_rights": [
        ((), "This clause grants broad rights over your data or content."),
        (("party", "data_action"), " Specifically, {party} {data_action}."),
        (("duration",), " This applies for {duration}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "late_fee_escalation": [
        ((), "This clause imposes escalating late fees or penalties."),
        (("fee", "what"), " It charges {fee} on {what}."),
        (("escalation", "trigger"), " That increases to {escalation} after {trigger}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "right_of_entry": [
        ((), "This clause allows entry to the premises."),
        (("party", "notice_terms"), " {party} may enter {notice_terms}."),
        (("purpose",), " This is for {purpose}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
    "fee_shifting": [
        ((), "This clause makes the losing side pay the other side's legal costs."),
        (("losing_party", "winning_party"), " The {losing_party} pays the {winning_party}."),
        (("recoverable_costs",), " This covers {recoverable_costs}."),
        (("consequence",), " The practical effect is {consequence}."),
    ],
}

# Regex to find any placeholder of the form {[a-z_]+} -- used only as a
# defensive check that a slot value itself isn't a stray "{something}".
_PLACEHOLDER_RE = re.compile(r"\{[a-z_]+\}")

# Blocklist of phrases the model must never emit (case-insensitive)
_BLOCKLIST = [
    "you should sign",
    "you should not sign",
    "this is enforceable",
    "this is unenforceable",
    "you will win",
    "you will lose",
    "the court will",
    "a judge will",
]

# Values the model uses to mean "I couldn't find this in the clause" -- these
# must be treated as MISSING (segment dropped), never inserted as if they
# were content. This is the direct fix for the "unclear from the text"
# leaking into prose.
_FILLER_VALUES = {
    "unclear from the text",
    "as stated in the clause",
    "n/a",
    "na",
    "not specified",
    "not applicable",
    "unknown",
    "none",
    "not stated",
    "not mentioned",
    "unclear",
    "",
}

_FALLBACK_TEXT = "[Specific detail could not be safely extracted; read the clause yourself.]"


def _clean_slot_value(value) -> str | None:
    """Return a usable slot value, or None if it should be treated as missing."""
    if not isinstance(value, str):
        return None
    value = value.strip().strip(".;, ")
    if not value:
        return None
    if value.lower() in _FILLER_VALUES:
        return None
    if _PLACEHOLDER_RE.search(value):
        return None
    return value


def _required_keys(label: str) -> list[str]:
    segments = EXPLANATION_SEGMENTS.get(label, [])
    keys: list[str] = []
    for required, _template in segments:
        for k in required:
            if k not in keys:
                keys.append(k)
    return keys


def build_fill_prompt(label: str, clause_text: str, field_names: list[str]) -> str:
    """Build the fill prompt asking the model for a JSON object of short,
    clause-grounded field values -- one per placeholder this label's
    explanation can use. Note: "caveat" is intentionally never one of these
    fields. The legal-disclaimer caveat text is fixed and appended by code
    only (see explain()); the model is never asked to author it.
    """
    if not field_names:
        return ""

    lines = [
        "You are extracting short facts from a contract clause to fill named "
        "fields in a plain-language explanation.",
        "",
        "The source clause text is:",
        '"""',
        clause_text.strip(),
        '"""',
        "",
        "Return ONLY a JSON object with exactly these keys:",
        json.dumps(field_names),
        "",
        "For each key, the value must be a short phrase (a few words) taken "
        "directly from the clause, describing that specific fact.",
        "If a field genuinely cannot be determined from the clause, use an "
        'empty string "" as its value -- do NOT write "unclear" or "not '
        'stated" or any other placeholder text as the value.',
        "Do NOT add legal advice, opinions, or predictions about enforceability.",
        "Do NOT cite statutes or legal standards.",
        "Do NOT add any keys beyond the ones listed.",
        "Respond with ONLY the JSON object. No prose, no markdown fences.",
    ]
    return "\n".join(lines)


def call_model_json(
    prompt: str,
    model: str = "gemma4:e2b-mlx",
    ollama_url: str = "http://localhost:11434",
    timeout: float = 30.0,
) -> dict | None:
    """POST to `{ollama_url}/api/generate` with `format: "json"` and return
    the parsed JSON object, or None on any network/parse failure.

    A failure here is logged loudly (not silently swallowed): losing an
    explanation's specifics is a quality issue, but pretending it succeeded
    (e.g. by returning {}) without saying so would hide a real fault.
    """
    url = ollama_url.rstrip("/") + "/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "options": {"temperature": 0.0},
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
    except Exception as exc:  # noqa: BLE001 - any transport failure is non-fatal here
        print(f"smallprint: explain: ollama request failed: {exc}", file=sys.stderr)
        return None

    try:
        response_text = json.loads(body)["response"]
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        print("smallprint: explain: failed to parse ollama envelope", file=sys.stderr)
        return None

    candidate = strip_json_fences(response_text)
    try:
        parsed = json.loads(candidate)
    except (json.JSONDecodeError, ValueError):
        try:
            parsed = json.loads(response_text)
        except (json.JSONDecodeError, ValueError):
            print(
                f"smallprint: explain: could not parse fill JSON (response: {response_text[:120]!r})",
                file=sys.stderr,
            )
            return None

    if not isinstance(parsed, dict):
        print("smallprint: explain: fill response was not a JSON object", file=sys.stderr)
        return None
    return parsed


def _render(label: str, slots: dict[str, str]) -> str:
    """Render the explanation from whichever segments have all their
    required slots filled. The base segment (required_keys == ()) is always
    included, so the result is never empty and never grammatically broken --
    a dropped segment simply means a shorter, still-correct sentence.
    """
    segments = EXPLANATION_SEGMENTS.get(label)
    if not segments:
        return f"This clause was flagged for: {TAXONOMY.get(label, 'a potential red flag')}."

    parts = []
    for required, template in segments:
        if all(slots.get(k) for k in required):
            parts.append(template.format(**{k: slots[k] for k in required}))
    return "".join(parts).strip()


def explain(
    flag: Flag,
    model: str = "gemma4:e2b-mlx",
    ollama_url: str = "http://localhost:11434",
    timeout: float = 30.0,
) -> Flag:
    """Explain a flagged clause by filling its explanation's optional slots.

    Returns a new `Flag` with `.explanation` set (Flag is frozen).

    Safety guard-rails:
      - The model only ever supplies short field VALUES, never sentence
        structure -- it cannot write a broken or dangling sentence.
      - A slot the model could not fill (empty, or a filler phrase like
        "unclear from the text") is dropped, never inserted as content.
      - If the assembled text still somehow contains a blocklisted phrase or
        a stray "{placeholder}", the whole explanation is replaced with a
        safe fallback string.
      - The CAVEAT is always appended in code; the model is never asked to
        write it.
    """
    label = flag.label
    clause_text = flag.clause_text

    field_names = _required_keys(label)
    slots: dict[str, str] = {}
    if field_names:
        prompt = build_fill_prompt(label, clause_text, field_names)
        raw = call_model_json(prompt, model=model, ollama_url=ollama_url, timeout=timeout)
        raw = raw or {}
        for key in field_names:
            cleaned = _clean_slot_value(raw.get(key))
            if cleaned is not None:
                slots[key] = cleaned

    text = _render(label, slots)

    # Guard-rail: blocklisted phrase anywhere in the assembled text -> fallback.
    if any(phrase in text.lower() for phrase in _BLOCKLIST):
        text = _FALLBACK_TEXT

    # Guard-rail: any stray unfilled placeholder somehow survived -> fallback.
    if _PLACEHOLDER_RE.search(text):
        text = _FALLBACK_TEXT

    text = text + " " + CAVEAT
    return dataclasses.replace(flag, explanation=text)
