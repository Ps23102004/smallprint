"""smallprint.taxonomy — contract-clause red-flag labels, severities, and classifier prompt template.

Pure data module: no logic, no I/O. The model classifies a clause against TAXONOMY and
returns a JSON object; severity is looked up in code from SEVERITY, never decided by the model.
"""

TAXONOMY: dict[str, str] = {
    "auto_renewal": "Renews automatically; short or buried cancellation window",
    "arbitration_waiver": "Forced arbitration; you give up court",
    "class_action_waiver": "Cannot join a class action",
    "unilateral_change": "They can change terms without your consent",
    "non_compete": "Restricts where you can work after leaving",
    "ip_assignment": "They own what you create — check the scope",
    "indemnification": "You cover THEIR legal costs",
    "liquidated_damages": "Fixed penalty if you breach",
    "termination_asymmetry": (
        "One party may terminate/cancel at will, with little notice, or without cause, "
        "while the other party needs cause, a long notice period, or must keep paying to "
        "exit. Must be about the RIGHT TO END the agreement or unequal notice periods "
        "specifically -- do NOT apply this label just because the clause is one-sided in "
        "some other way (fees, indemnity, IP, rule changes); that one-sidedness alone is "
        "not termination_asymmetry. Not the same as a cancellation/renewal notice window "
        "(that's auto_renewal) or a landlord's notice before entering the property (that's "
        "right_of_entry)."
    ),
    "personal_guarantee": "Your personal assets back a business obligation",
    "data_rights": "Broad licence over your data or content",
    "late_fee_escalation": "Compounding penalties or default interest",
    "right_of_entry": "Landlord entry with little or no notice",
    "fee_shifting": (
        "A 'prevailing party' / 'loser pays' clause: in a lawsuit or dispute BETWEEN THE "
        "TWO PARTIES, one side must pay the other side's attorneys' fees or costs of "
        "enforcement. Do NOT apply this label just because attorneys' fees are mentioned as "
        "part of an indemnification obligation (covering the other party's costs from a "
        "THIRD-PARTY claim) -- that is indemnification, not fee_shifting. Do NOT apply it "
        "to a clause with no dispute/lawsuit/enforcement language at all."
    ),
}

# label -> severity, assigned ONCE here by a human/architect judgment call —
# never re-derived by the model at runtime.
SEVERITY: dict[str, str] = {
    "arbitration_waiver": "critical",
    "class_action_waiver": "critical",
    "non_compete": "critical",
    "personal_guarantee": "critical",
    "auto_renewal": "caution",
    "unilateral_change": "caution",
    "ip_assignment": "caution",
    "indemnification": "caution",
    "termination_asymmetry": "caution",
    "data_rights": "caution",
    "late_fee_escalation": "caution",
    "right_of_entry": "caution",
    "liquidated_damages": "note",
    "fee_shifting": "note",
}

# Built from TAXONOMY so the listing can never drift out of sync with the dict above.
_TAXONOMY_LISTING = "\n".join(
    f"{i}. {label}\n   {desc}" for i, (label, desc) in enumerate(TAXONOMY.items(), start=1)
)

# Exact classifier prompt sent to the model. Has exactly ONE placeholder,
# {clause_text}, filled by classify.py via PROMPT_TEMPLATE.format(clause_text=...).
#
# Returns a LIST of labels, not one. A single clause can legitimately match more
# than one category (e.g. forced arbitration language AND a class-action bar in
# the same sentence) and SPEC.md is explicit that false negatives matter more
# than false positives here -- silently keeping only "the best" label drops a
# real flag. "confidence" is deliberately NOT requested: this model always
# returned 1.0 for it in practice, which is noise dressed up as a signal, so
# the field was removed everywhere rather than displayed dishonestly.
PROMPT_TEMPLATE: str = (
    "You are a clause-classification engine. You receive ONE clause from a contract.\n"
    "Decide which of the red-flag categories below the clause matches. A clause CAN "
    "match more than one category at once -- return every one that genuinely applies, "
    "not just the single best match.\n\n"
    "=== TAXONOMY (you may ONLY pick from these 14 labels) ===\n\n"
    f"{_TAXONOMY_LISTING}\n\n"
    "=== RULES ===\n"
    "- Return ALL labels that genuinely apply, as a JSON list. Do not limit yourself "
    "to one label just because it's the most severe -- if the clause combines forced "
    "arbitration with a class-action bar, return BOTH arbitration_waiver and "
    "class_action_waiver.\n"
    "- If NO label fits, return an empty list: [].\n"
    "- \"quote\" must be a verbatim substring of the clause you were given, at most 280 "
    "characters, that supports the labels you picked.\n"
    "- Do NOT invent a label. Do NOT add fields.\n"
    "- Respond with ONLY the JSON object. No prose.\n\n"
    "=== CLAUSE TO CLASSIFY ===\n"
    '"""\n{clause_text}\n"""\n\n'
    "Return:\n"
    '{{"labels": ["<zero or more of the 14 labels>"], "quote": "<verbatim substring>"}}'
)
