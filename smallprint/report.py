import json
import html
from typing import List

# Expected Flag fields from smallprint.classify
# label: str, severity: str, quote: str, explanation: str, clause_text: str, clause_index: int
#
# Note: there is deliberately no "confidence" field rendered anywhere in this
# module. The underlying 2B model always returned 1.0 for it in practice --
# a constant is not a calibrated signal, and showing "confidence 100%" next
# to every flag falsely implied one. A missing field is honest; a fake one
# is not. See QUALITY-LOG.md / SPEC.md.

SEVERITY_ORDER = ["critical", "caution", "note"]
SEVERITY_COLORS = {
    "critical": "\033[31m",
    "caution": "\033[33m",
    "note": "\033[36m",
}
RESET = "\033[0m"

DISCLAIMER_LINES = [
    "This is not legal advice.",
    "A clean report does not mean a safe contract.",
    "The tool surfaces known patterns and cannot prove nothing was missed.",
    "Unusual clauses warrant a lawyer.",
]
DISCLAIMER_TEXT = "\n".join(DISCLAIMER_LINES)


def _human_label(label: str) -> str:
    return label.replace("_", " ").title()


def _group_flags(flags: List) -> List[tuple]:
    groups = {s: [] for s in SEVERITY_ORDER}
    for f in flags:
        sev = f.severity.lower()
        if sev in groups:
            groups[sev].append(f)
        else:
            # unknown severity -> put at end
            groups.setdefault(sev, []).append(f)
    ordered = []
    for sev in SEVERITY_ORDER:
        if groups.get(sev):
            ordered.append((sev, groups[sev]))
    # include any other severities
    for sev, lst in groups.items():
        if sev not in SEVERITY_ORDER and lst:
            ordered.append((sev, lst))
    return ordered


def render_terminal(flags: list, input_name: str) -> str:
    count = len(flags)
    lines = []
    lines.append(f"smallprint report: {input_name}")
    lines.append(f"Flags found: {count}")
    lines.append("")

    if count == 0:
        lines.append("No known patterns were found.")
        lines.append("")
    else:
        for sev, group in _group_flags(flags):
            lines.append(sev.upper())
            lines.append("-" * len(sev))
            for f in group:
                label = _human_label(f.label)
                color = SEVERITY_COLORS.get(sev, "")
                lines.append(f"{color}{label}{RESET}")
                lines.append(f'  Quote: "{f.quote}"')
                lines.append(f"  Explanation: {f.explanation}")
                lines.append("")
            lines.append("")

    lines.append("DISCLAIMER")
    lines.append("-" * 10)
    lines.extend(DISCLAIMER_LINES)
    return "\n".join(lines)


def render_json(flags: list) -> str:
    out = []
    for f in flags:
        out.append({
            "label": f.label,
            "severity": f.severity,
            "quote": f.quote,
            "explanation": f.explanation,
            "clause_index": f.clause_index,
        })
    return json.dumps(out, indent=2)


def render_html(flags: list, input_name: str) -> str:
    count = len(flags)
    esc_name = html.escape(str(input_name))
    style = """
body { font-family: system-ui, sans-serif; margin: 2rem; color:#222; }
h1 { font-size:1.4rem; }
h2 { font-size:1.1rem; margin-top:1.5rem; text-transform:capitalize; }
.card { border:1px solid #ddd; border-radius:8px; padding:1rem; margin:0.75rem 0; }
.critical { border-left:6px solid #c62828; background:#ffefef; }
.caution { border-left:6px solid #c27a00; background:#fff8e6; }
.note { border-left:6px solid #5a6d8a; background:#f0f4f8; }
.label { font-weight:600; }
.quote { font-style:italic; margin:0.5rem 0; white-space:pre-wrap; }
.expl { margin-top:0.5rem; }
.disclaimer { margin-top:2rem; padding:1rem; border:2px solid #c00; background:#fff0f0; font-size:0.9rem; }
"""
    parts = []
    parts.append("<!DOCTYPE html>")
    parts.append("<html lang='en'><head><meta charset='utf-8'><title>smallprint report</title>")
    parts.append(f"<style>{style}</style></head><body>")
    parts.append(f"<h1>smallprint report: {esc_name}</h1>")
    parts.append(f"<p>Flags found: {count}</p>")

    if count == 0:
        parts.append("<p>No known patterns were found.</p>")
    else:
        for sev, group in _group_flags(flags):
            parts.append(f"<h2>{html.escape(sev)}</h2>")
            for f in group:
                label = _human_label(f.label)
                css = {"critical": "critical", "caution": "caution", "note": "note"}.get(sev, "note")
                parts.append(f"<div class='card {css}'>")
                parts.append(f"<div class='label'>{html.escape(label)}</div>")
                parts.append(f"<div class='quote'>“{html.escape(f.quote)}”</div>")
                parts.append(f"<div class='expl'>{html.escape(f.explanation)}</div>")
                parts.append("</div>")
    parts.append("<div class='disclaimer'>")
    for line in DISCLAIMER_LINES:
        parts.append(f"<div>{html.escape(line)}</div>")
    parts.append("</div>")
    parts.append("</body></html>")
    return "\n".join(parts)