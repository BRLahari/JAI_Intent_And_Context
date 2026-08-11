"""Deterministic rejection of semantically-close-but-different questions.

Embedding similarity cannot separate "highest" from "lowest" or "top 10" from
"top 20". These are the cases that would otherwise produce a confident wrong answer,
so they are asserted individually rather than as a single table of booleans.
"""

import pytest
from langflow.services.answer_cache.guards import evaluate_guards

SCOPE = "user:1"


def guard(left: str, right: str, *, incoming_scope: str = SCOPE, candidate_scope: str = SCOPE):
    return evaluate_guards(
        left,
        right,
        incoming_scope_key=incoming_scope,
        candidate_scope_key=candidate_scope,
    )


class TestRejects:
    @pytest.mark.parametrize(
        ("left", "right", "expected_reason"),
        [
            (
                "Which SKUs are at highest stockout risk?",
                "Which SKUs are at lowest stockout risk?",
                "polarity_mismatch:magnitude",
            ),
            (
                "Which suppliers increased lead time?",
                "Which suppliers decreased lead time?",
                "polarity_mismatch:direction",
            ),
            ("Sales in the last 30 days", "Sales in the next 30 days", "polarity_mismatch:temporal"),
            ("Orders with a supplier", "Orders without a supplier", "polarity_mismatch:negation"),
            ("Show me the top 10 delayed orders", "Show me the top 20 delayed orders", "numeric_mismatch"),
            ("Stock level for SKU ABC-123", "Stock level for SKU XYZ-999", "numeric_mismatch"),
        ],
    )
    def test_dangerous_near_misses_are_rejected(self, left, right, expected_reason):
        result = guard(left, right)
        assert not result.passed
        assert result.reason == expected_reason

    def test_cross_scope_is_rejected_even_for_identical_text(self):
        result = guard("same question", "same question", candidate_scope="user:2")
        assert not result.passed
        assert result.reason == "scope_mismatch"

    def test_identifier_swap_is_rejected(self):
        result = guard("Status of order ACME1", "Status of order ACME2")
        assert not result.passed


class TestAccepts:
    @pytest.mark.parametrize(
        ("left", "right"),
        [
            # The whole point of the feature: a reworded repeat must survive. An
            # earlier version put ordinary verbs like "have" in the polarity sets,
            # which rejected exactly this case.
            (
                "Which SKUs are at highest stockout risk?",
                "What items have the greatest stockout risk?",
            ),
            (
                "Which SKUs are at highest stockout risk?",
                "what skus have the highest stock out risk",
            ),
            ("Stock level for SKU ABC-123", "What is the stock level of SKU ABC-123?"),
            ("Which SKUs are running low?", "What is running low right now?"),
        ],
    )
    def test_reworded_repeats_pass(self, left, right):
        result = guard(left, right)
        assert result.passed, f"unexpectedly rejected: {result.reason}"

    def test_identical_questions_pass(self):
        assert guard("Which SKUs are at risk?", "Which SKUs are at risk?").passed
