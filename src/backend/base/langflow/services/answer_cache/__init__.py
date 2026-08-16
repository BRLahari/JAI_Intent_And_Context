"""Answer reuse for the Agent Workspace.

Recognises a repeat question by meaning, then decides — without calling a model —
whether the prior answer is still true. Question identity and answer validity are kept
strictly separate: identity comes from normalisation plus embeddings, validity comes
from re-probing every data source the original run actually read.

See ``freshness/base.py`` for the contract that keeps this generic across flows.
"""

from __future__ import annotations

from .guards import GuardResult, evaluate_guards
from .normalization import (
    QuestionClass,
    build_scope_key,
    classify_question,
    normalize_question,
    question_hash,
    ttl_for_class,
)

__all__ = [
    "GuardResult",
    "QuestionClass",
    "build_scope_key",
    "classify_question",
    "evaluate_guards",
    "normalize_question",
    "question_hash",
    "ttl_for_class",
]
