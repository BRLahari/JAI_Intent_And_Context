"""Pins the calibration that makes a low similarity threshold safe.

The threshold was derived from this deployment's real question history, not chosen by
feel. The measured similarities are recorded here so the reasoning survives: the guards
are what provide precision, and they must keep rejecting the dangerous pairs even though
those pairs score *higher* than most genuine repeats.

If a change to the guards or to normalisation breaks one of these, lowering the
threshold stops being safe -- which is exactly what this file exists to catch.
"""

import pytest
from langflow.services.answer_cache.guards import evaluate_guards
from lfx.services.settings.groups.variables import VariablesSettings

SCOPE = "user:calibration"

# (question_a, question_b, measured_cosine) from the real corpus.
# Same meaning: a cache SHOULD reuse across these.
REAL_PARAPHRASES = [
    ("Which SKUs are at highest stockout risk?", "Which SKUs have the greatest stockout risk?", 0.947),
    ("What items have the greatest stockout risk?", "Which SKUs have the greatest stockout risk?", 0.844),
    ("What items have the greatest stockout risk?", "Which SKUs are at highest stockout risk?", 0.792),
]

# Different meaning, and they score high enough that the threshold alone cannot stop them.
REAL_TRAPS = [
    ("Which SKUs are at highest stockout risk?", "Which SKUs are at lowest stockout risk?", 0.923),
    ("Which SKUs are at lowest stockout risk?", "Which SKUs have the greatest stockout risk?", 0.902),
    ("What items have the greatest stockout risk?", "Which SKUs are at lowest stockout risk?", 0.746),
]


def guard(a: str, b: str):
    return evaluate_guards(a, b, incoming_scope_key=SCOPE, candidate_scope_key=SCOPE)


class TestThresholdDefault:
    def test_default_admits_real_paraphrases(self):
        threshold = VariablesSettings().answer_cache_similarity_threshold
        lowest_real_paraphrase = min(score for *_, score in REAL_PARAPHRASES)
        assert threshold <= lowest_real_paraphrase, (
            f"threshold {threshold} would reject a real paraphrase scoring "
            f"{lowest_real_paraphrase}; recalibrate before raising it"
        )

    def test_default_is_not_so_low_it_admits_unrelated_questions(self):
        # "What SharePoint sites do we have?" vs "list sites" measured 0.437 -- genuinely
        # the same intent, but below most *different* pairs. Reaching it would admit
        # unrelated questions, so that miss is accepted deliberately.
        assert VariablesSettings().answer_cache_similarity_threshold > 0.5


class TestGuardsCarryPrecision:
    @pytest.mark.parametrize(("left", "right", "score"), REAL_TRAPS)
    def test_traps_are_rejected_however_similar(self, left, right, score):
        result = guard(left, right)
        assert not result.passed, (
            f"{left!r} vs {right!r} scored {score} and must never be reused; "
            "the threshold cannot catch this because genuine repeats score lower"
        )
        assert result.reason == "polarity_mismatch:magnitude"

    @pytest.mark.parametrize(("left", "right", "score"), REAL_PARAPHRASES)
    def test_real_paraphrases_survive_the_guards(self, left, right, score):
        assert guard(left, right).passed, (
            f"{left!r} vs {right!r} scored {score} and is a genuine repeat; "
            "rejecting it means the cache can never hit on real traffic"
        )

    def test_traps_outscore_genuine_repeats(self):
        # The property that justifies the whole design: precision cannot come from the
        # threshold, because the worst trap scores above the weakest true paraphrase.
        assert max(s for *_, s in REAL_TRAPS) > min(s for *_, s in REAL_PARAPHRASES)
