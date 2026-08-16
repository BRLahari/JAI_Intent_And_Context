"""Question canonicalisation and cheap, rule-based question classification.

Two questions that mean the same thing rarely arrive as the same string. Normalising
before hashing lets the exact-match tier catch trivial restatements ("Which SKUs are
at highest stockout risk?" vs "which skus are at highest stockout risk") without any
embedding call at all, and gives the semantic tier a cleaner input.

Classification is deliberately rule-based rather than model-based: the whole point of
this layer is to avoid spending tokens, so a lookup that had to call an LLM to decide
whether it could skip calling an LLM would defeat itself.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import timedelta
from enum import StrEnum

# Domain synonyms folded to a single canonical token before hashing. Keeping this as
# plain data means the glossary can grow from real shadow-mode misses without touching
# the algorithm. Keys must be lowercase; multi-word phrases are matched before words.
SYNONYMS: dict[str, str] = {
    "stock keeping unit": "sku",
    "stock-keeping unit": "sku",
    "part number": "sku",
    "item number": "sku",
    "item code": "sku",
    "product code": "sku",
    "out of stock": "stockout",
    "out-of-stock": "stockout",
    "oos": "stockout",
    "stock out": "stockout",
    "running low": "stockout risk",
    "running out": "stockout risk",
    "inventory level": "stock level",
    "on hand": "stock level",
    "on-hand": "stock level",
    "purchase order": "po",
    "delivery date": "eta",
    "estimated arrival": "eta",
    "lead time": "leadtime",
}

# Dropped before hashing. Intentionally small: aggressive stopword removal collapses
# genuinely different questions ("orders with no supplier" vs "orders with a supplier").
_FILLER_WORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "please",
        "kindly",
        "could",
        "would",
        "can",
        "you",
        "me",
        "us",
        "tell",
        "show",
        "give",
        "just",
        "hey",
        "hi",
        "so",
    }
)

_PUNCTUATION_RE = re.compile(r"[^\w\s%$.-]+")
_WHITESPACE_RE = re.compile(r"\s+")
_MULTI_WORD_SYNONYMS = tuple(sorted((k for k in SYNONYMS if " " in k or "-" in k), key=len, reverse=True))
_SINGLE_WORD_SYNONYMS = {k: v for k, v in SYNONYMS.items() if " " not in k and "-" not in k}


class QuestionClass(StrEnum):
    """How quickly the true answer to a question goes out of date."""

    DEFINITIONAL = "definitional"
    """Meaning does not depend on live data — definitions, formulas, how-does-X-work."""

    SLOW = "slow"
    """Depends on data that moves on the order of weeks — org structure, regions, catalogues."""

    OPERATIONAL = "operational"
    """Depends on data that moves constantly — stock, orders, risk, anything "current"."""

    UNCACHEABLE = "uncacheable"
    """Must never be reused — personal, time-relative, or side-effecting."""


TTL_BY_CLASS: dict[QuestionClass, timedelta | None] = {
    QuestionClass.DEFINITIONAL: timedelta(days=90),
    QuestionClass.SLOW: timedelta(days=14),
    QuestionClass.OPERATIONAL: timedelta(hours=4),
    QuestionClass.UNCACHEABLE: None,
}

# Ordered most-restrictive first: a question that trips an uncacheable marker is
# uncacheable even if it also looks definitional.
_UNCACHEABLE_MARKERS = (
    # "my " is deliberately absent. It was here to keep personal questions out of reuse,
    # but that job belongs to the scope key: `user:{uuid}` is inside both the unique
    # constraint and the vector filter, so one person's answer is unreachable to another
    # whatever the wording. Treating the word as a marker bought no safety and silently
    # excluded an entire domain -- every Microsoft 365 question is about *my* mailbox or
    # *my* drive, so nothing from Outlook, OneDrive, SharePoint or PowerPoint was ever
    # recorded, and the Memory tab stayed empty for them.
    #
    # Time-sensitivity, the real reason "my latest emails" must not be replayed, is caught
    # by the operational markers below ("latest", "recent", "now", "today"), which give a
    # 4-hour TTL rather than silence.
    "i asked",
    "we asked",
    "last time",
    "earlier",
    "previous question",
    "yesterday",
    "just now",
    "summarize what",
    "summarise what",
)

_OPERATIONAL_MARKERS = (
    "current",
    "currently",
    "right now",
    "today",
    "this week",
    "this month",
    "at risk",
    "highest",
    "lowest",
    "top ",
    "bottom ",
    "latest",
    "recent",
    "trending",
    "now",
    "urgent",
    "overdue",
    "late",
    "pending",
    "open ",
    "remaining",
    "available",
    "stockout",
    "backorder",
    "shortage",
)

# Deliberately narrow. Loose markers like a bare "how is" would swallow "how is
# inventory looking today", which is operational and would then be handed a 90-day
# TTL — a false positive in the one direction that actually hurts.
_DEFINITIONAL_MARKERS = (
    "what does",
    "what is the definition",
    "definition of",
    "define ",
    "meaning of",
    "what counts as",
    "difference between",
    "explain how",
)

# "how is/are/do we <something> calculated" and friends: definitional phrasing that
# only counts when an explicit derivation verb is present.
_DEFINITIONAL_DERIVATION_RE = re.compile(
    r"\bhow\s+(?:is|are|do|does|did)\b.{0,60}?\b"
    r"(?:calculat\w*|comput\w*|deriv\w*|defin\w*|measur\w*|determin\w*|work\w*)\b",
)


def _fold_synonyms(text: str) -> str:
    """Replace domain synonyms with a canonical token, longest phrase first."""
    for phrase in _MULTI_WORD_SYNONYMS:
        if phrase in text:
            text = text.replace(phrase, SYNONYMS[phrase])
    return " ".join(_SINGLE_WORD_SYNONYMS.get(word, word) for word in text.split())


def normalize_question(question: str) -> str:
    """Return a canonical form of ``question`` for hashing and embedding.

    Casefolds, strips accents and punctuation, folds domain synonyms, and drops a
    small set of filler words. Word order is preserved — reordering would make
    "supplier delays for SKU A" collide with "SKU A delays for supplier".
    """
    if not question:
        return ""

    text = unicodedata.normalize("NFKD", question)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold()
    text = _PUNCTUATION_RE.sub(" ", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    text = _fold_synonyms(text)
    words = [w for w in text.split() if w not in _FILLER_WORDS]
    return " ".join(words)


def question_hash(normalized_question: str, scope_key: str, flow_id: str | None = None) -> str:
    """Hash a normalised question together with its reuse scope and originating flow.

    The scope is inside the hash, not merely beside it, so two users asking the same
    question produce different hashes and cannot collide even if a query forgets to
    filter on scope.

    The flow is included because an answer belongs to the pipeline that produced it:
    the same words asked of an inventory agent and a documents agent are different
    questions with different sources. Without this they would also collide on the
    ``(scope_key, question_hash)`` unique constraint and silently overwrite one another.
    """
    payload = f"{scope_key}\x00{flow_id or ''}\x00{normalized_question}".encode()
    return hashlib.sha256(payload).hexdigest()


def classify_question(question: str) -> QuestionClass:
    """Classify how fast ``question``'s answer decays, using markers only.

    Defaults to ``OPERATIONAL`` — the short-TTL, freshness-must-be-proven class —
    because guessing wrong in that direction costs a re-run, while guessing wrong in
    the other direction serves a stale answer.
    """
    text = f" {question.casefold().strip()} "

    if any(marker in text for marker in _UNCACHEABLE_MARKERS):
        return QuestionClass.UNCACHEABLE
    # Definitional phrasing is checked before topic words on purpose: "how is stockout
    # risk calculated" is a question about a formula, not about today's stock, even
    # though it mentions an operational subject.
    if any(marker in text for marker in _DEFINITIONAL_MARKERS) or _DEFINITIONAL_DERIVATION_RE.search(text):
        return QuestionClass.DEFINITIONAL
    if any(marker in text for marker in _OPERATIONAL_MARKERS):
        return QuestionClass.OPERATIONAL
    return QuestionClass.OPERATIONAL


def ttl_for_class(question_class: QuestionClass) -> timedelta | None:
    """Return the cache lifetime for a class, or ``None`` when it must not be cached."""
    return TTL_BY_CLASS.get(question_class)


def build_scope_key(user_id: str) -> str:
    """Return the v1 reuse boundary.

    Per-user only: a cached answer is replayable solely to the person who produced it.
    Group- or tenant-wide reuse would change only this function, which is why the
    boundary is a single derived string rather than a scattered set of filters.
    """
    return f"user:{user_id}"
