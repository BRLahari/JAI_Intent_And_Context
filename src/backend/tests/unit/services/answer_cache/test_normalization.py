"""Question canonicalisation, hashing, and class assignment."""

from datetime import timedelta

import pytest
from langflow.services.answer_cache.normalization import (
    QuestionClass,
    build_scope_key,
    classify_question,
    normalize_question,
    question_hash,
    ttl_for_class,
)


class TestNormalizeQuestion:
    @pytest.mark.parametrize(
        ("left", "right"),
        [
            ("Which SKUs are at highest stockout risk?", "which skus are at highest stock out risk"),
            ("What is OOS right now?", "what is out of stock right now"),
            ("Show part number delays", "Show SKU delays"),
            ("  Extra   whitespace  here ", "extra whitespace here"),
        ],
    )
    def test_equivalent_phrasings_collapse_to_the_same_form(self, left, right):
        assert normalize_question(left) == normalize_question(right)

    def test_word_order_is_preserved(self):
        # Collapsing order would make these collide, and they are different questions.
        assert normalize_question("supplier delays for SKU A") != normalize_question("SKU A delays for supplier")

    def test_empty_input_is_handled(self):
        assert normalize_question("") == ""


class TestQuestionHash:
    def test_scope_is_inside_the_hash(self):
        normalized = normalize_question("which skus are at risk")
        assert question_hash(normalized, build_scope_key("user-1")) != question_hash(
            normalized, build_scope_key("user-2")
        )

    def test_flow_is_inside_the_hash(self):
        # Without this the same question in two flows collides on the
        # (scope_key, question_hash) unique constraint and overwrites the other.
        normalized = normalize_question("which skus are at risk")
        scope = build_scope_key("user-1")
        assert question_hash(normalized, scope, "flow-a") != question_hash(normalized, scope, "flow-b")

    def test_is_deterministic(self):
        normalized = normalize_question("which skus are at risk")
        scope = build_scope_key("user-1")
        assert question_hash(normalized, scope, "flow-a") == question_hash(normalized, scope, "flow-a")


class TestClassifyQuestion:
    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            # Definitional phrasing wins over an operational topic word. Before this
            # was ordered correctly, "stockout" dragged these into OPERATIONAL.
            ("How is stockout risk calculated?", QuestionClass.DEFINITIONAL),
            ("How do we calculate stockout risk?", QuestionClass.DEFINITIONAL),
            ("What does OTIF mean?", QuestionClass.DEFINITIONAL),
            ("Explain how the risk score works", QuestionClass.DEFINITIONAL),
            # ...but loose "how is"/"how are" must NOT capture live questions.
            ("How is inventory looking today?", QuestionClass.OPERATIONAL),
            ("How are we doing on stockouts?", QuestionClass.OPERATIONAL),
            ("Which SKUs are at highest stockout risk?", QuestionClass.OPERATIONAL),
            ("Summarize what I asked yesterday", QuestionClass.UNCACHEABLE),
            ("What did I ask last time?", QuestionClass.UNCACHEABLE),
        ],
    )
    def test_classification(self, question, expected):
        assert classify_question(question) is expected

    def test_unknown_questions_default_to_operational(self):
        # The conservative direction: short TTL, freshness must be proven.
        assert classify_question("zxcv qwerty asdf") is QuestionClass.OPERATIONAL


class TestTtlForClass:
    def test_uncacheable_has_no_lifetime(self):
        assert ttl_for_class(QuestionClass.UNCACHEABLE) is None

    def test_operational_is_shorter_than_definitional(self):
        operational = ttl_for_class(QuestionClass.OPERATIONAL)
        definitional = ttl_for_class(QuestionClass.DEFINITIONAL)
        assert isinstance(operational, timedelta)
        assert isinstance(definitional, timedelta)
        assert operational < definitional


class TestBuildScopeKey:
    def test_is_per_user_in_v1(self):
        assert build_scope_key("abc") == "user:abc"
