"""Deterministic rejection of semantically-close-but-different questions.

Embedding similarity is the wrong tool for the distinctions that matter most here.
"Which SKUs are at highest stockout risk?" and "Which SKUs are at lowest stockout
risk?" differ by one word, sit far above any usable cosine threshold, and have
opposite answers. So does "top 10" vs "top 20", and "orders with a supplier" vs
"orders without a supplier".

These guards run after the vector search and before anything is treated as a hit.
They are cheap, deterministic, and biased towards rejection: a false reject costs one
ordinary agent run, while a false accept hands someone a confidently wrong answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Each group is a set of mutually-exclusive polarities. Two questions may only match
# if they select the same member of every group either of them touches.
#
# Membership is restricted to words that are genuinely contrastive. Ordinary English
# verbs and prepositions ("has", "have", "with", "only") must stay out: they appear
# incidentally in almost every phrasing, and including them rejects the exact
# reworded-repeat case this whole feature exists to catch.
_POLARITY_GROUPS: tuple[tuple[str, frozenset[str], frozenset[str]], ...] = (
    (
        "magnitude",
        frozenset({"highest", "high", "most", "max", "maximum", "top", "largest", "biggest", "greatest"}),
        frozenset({"lowest", "low", "least", "min", "minimum", "bottom", "smallest", "fewest"}),
    ),
    (
        "direction",
        frozenset({"increase", "increased", "increasing", "rising", "rose", "growth", "gained"}),
        frozenset({"decrease", "decreased", "decreasing", "falling", "fell", "decline", "dropped"}),
    ),
    (
        "temporal",
        frozenset({"before", "prior", "earlier", "past", "previous"}),
        frozenset({"after", "since", "upcoming", "next"}),
    ),
    (
        # Only explicit negators. The positive side is deliberately empty: an
        # affirmative question carries no marker, so "orders with a supplier" records
        # nothing while "orders without a supplier" records "negative", and the two
        # cannot match. That asymmetry is the point.
        "negation",
        frozenset(),
        frozenset({"without", "excluding", "exclude", "missing", "lacking", "never", "none", "not", "no"}),
    ),
    (
        "ordering",
        frozenset({"ascending", "asc", "oldest"}),
        frozenset({"descending", "desc", "newest"}),
    ),
)

_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")
# Identifier-ish tokens: SKU codes, ticket refs, ALLCAPS acronyms. These are exactly
# the tokens embeddings blur together, and exactly the ones that change the answer.
_IDENTIFIER_RE = re.compile(r"\b(?=\w*\d)(?=\w*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\b|\b[A-Z]{2,}\b")
_WORD_RE = re.compile(r"[a-z]+")


@dataclass(frozen=True, slots=True)
class GuardResult:
    """Outcome of the deterministic guard pass."""

    passed: bool
    reason: str | None = None
    details: dict[str, list[str]] = field(default_factory=dict)


def _words(question: str) -> set[str]:
    return set(_WORD_RE.findall(question.casefold()))


def _polarity_signature(question: str) -> dict[str, str]:
    """Map each polarity group this question touches to the side it picked.

    A question that uses both sides of a group (rare, e.g. "highest and lowest") is
    recorded as ``both`` so it only ever matches another question doing the same.
    """
    words = _words(question)
    signature: dict[str, str] = {}
    for name, positive, negative in _POLARITY_GROUPS:
        hit_positive = bool(words & positive)
        hit_negative = bool(words & negative)
        if hit_positive and hit_negative:
            signature[name] = "both"
        elif hit_positive:
            signature[name] = "positive"
        elif hit_negative:
            signature[name] = "negative"
    return signature


def _numbers(question: str) -> set[str]:
    return set(_NUMBER_RE.findall(question))


def _identifiers(question: str) -> set[str]:
    return {token.upper() for token in _IDENTIFIER_RE.findall(question)}


def evaluate_guards(
    incoming_question: str,
    candidate_question: str,
    *,
    incoming_scope_key: str,
    candidate_scope_key: str,
) -> GuardResult:
    """Decide whether ``candidate_question`` may stand in for ``incoming_question``.

    Both questions must be the **raw** user text, not the normalised form —
    normalisation casefolds and strips punctuation, which destroys the identifier and
    acronym signals this relies on.
    """
    # Scope is already inside the question hash and the SQL unique constraint. Checking
    # it a third time here is cheap and means no future refactor of either of those can
    # quietly open a cross-scope path.
    if incoming_scope_key != candidate_scope_key:
        return GuardResult(
            passed=False,
            reason="scope_mismatch",
            details={"incoming": [incoming_scope_key], "candidate": [candidate_scope_key]},
        )

    incoming_polarity = _polarity_signature(incoming_question)
    candidate_polarity = _polarity_signature(candidate_question)
    for group in {*incoming_polarity, *candidate_polarity}:
        if incoming_polarity.get(group) != candidate_polarity.get(group):
            return GuardResult(
                passed=False,
                reason=f"polarity_mismatch:{group}",
                details={
                    "incoming": [incoming_polarity.get(group) or "none"],
                    "candidate": [candidate_polarity.get(group) or "none"],
                },
            )

    incoming_numbers = _numbers(incoming_question)
    candidate_numbers = _numbers(candidate_question)
    if incoming_numbers != candidate_numbers:
        return GuardResult(
            passed=False,
            reason="numeric_mismatch",
            details={"incoming": sorted(incoming_numbers), "candidate": sorted(candidate_numbers)},
        )

    incoming_identifiers = _identifiers(incoming_question)
    candidate_identifiers = _identifiers(candidate_question)
    if incoming_identifiers != candidate_identifiers:
        return GuardResult(
            passed=False,
            reason="identifier_mismatch",
            details={"incoming": sorted(incoming_identifiers), "candidate": sorted(candidate_identifiers)},
        )

    return GuardResult(passed=True)
