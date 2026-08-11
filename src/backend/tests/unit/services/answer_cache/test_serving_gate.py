"""The four conditions that must ALL hold before a cached answer replaces a run.

``CacheDecision.is_servable`` is the single gate the workspace stream trusts. Each test
here removes exactly one condition and asserts serving is refused, because every one of
these has a concrete failure it prevents:

- shadow mode on            -> measurement phase must never leak an answer to a user
- not a fresh hit           -> stale or unverified data must never be replayed
- no verbatim answer stored -> a 120-char ledger hint must never be served as an answer
- weak source token         -> row-count-only freshness cannot see in-place updates
"""

from langflow.services.answer_cache.service import CacheDecision, CacheVerdict

STRONG = [
    {
        "source_type": "table",
        "resource_id": "analytics.vw_reorder_candidates",
        "version_token": "rows=1236;md5=27319d39242b9309c32d3f0ff2fafb08",
        "probed": True,
    }
]
TIMESTAMP_STRONG = [
    {
        "source_type": "table",
        "resource_id": "analytics.orders",
        "version_token": "rows=88;newest=2026-08-09 01:00:00+00",
        "probed": True,
    }
]
WEAK = [
    {
        "source_type": "table",
        "resource_id": "analytics.huge_table",
        "version_token": "rows=9000000;weak=rowcount_only",
        "probed": True,
    }
]
UNPROBED = [
    {
        "source_type": "sharepoint_item",
        "resource_id": "abc",
        "version_token": None,
        "probed": False,
    }
]


def decision(**overrides) -> CacheDecision:
    base = {
        "verdict": CacheVerdict.HIT_FRESH,
        "shadow_mode": False,
        "answer_text": "Here are the SKUs at highest stockout risk...",
        "freshness": STRONG,
    }
    base.update(overrides)
    return CacheDecision(**base)


class TestServes:
    def test_fresh_hit_with_strong_md5_token_serves(self):
        assert decision().is_servable is True

    def test_fresh_hit_with_timestamp_token_serves(self):
        assert decision(freshness=TIMESTAMP_STRONG).is_servable is True


class TestRefuses:
    def test_shadow_mode_always_wins(self):
        assert decision(shadow_mode=True).is_servable is False

    def test_stale_hit_never_serves(self):
        assert decision(verdict=CacheVerdict.HIT_STALE).is_servable is False

    def test_missing_answer_text_never_serves(self):
        # Entries recorded before verbatim storage exist and are otherwise valid;
        # they must fall through to a normal run, not serve their display hint.
        assert decision(answer_text=None).is_servable is False
        assert decision(answer_text="").is_servable is False

    def test_weak_rowcount_token_never_serves(self):
        # 9M rows can change values while the count holds. Plan reuse only.
        assert decision(freshness=WEAK).is_servable is False

    def test_one_weak_source_among_strong_ones_refuses(self):
        assert decision(freshness=STRONG + WEAK).is_servable is False

    def test_unprobed_source_refuses(self):
        assert decision(freshness=UNPROBED).is_servable is False

    def test_empty_freshness_refuses_for_data_backed_questions(self):
        # No recorded sources means nothing was verified, not "nothing changed".
        assert decision(freshness=[]).is_servable is False


class TestSourcelessAnswers:
    def test_a_question_that_read_nothing_can_still_serve(self):
        # "How is stockout risk calculated?" is answered from the model's own
        # knowledge: there is no data behind it, so there is nothing that can go
        # stale. Refusing these permanently blocked the safest, longest-lived
        # entries in the cache (90-day definitional TTL).
        assert decision(freshness=[], sourceless=True).is_servable is True

    def test_sourceless_still_obeys_every_other_gate(self):
        assert decision(freshness=[], sourceless=True, shadow_mode=True).is_servable is False
        assert decision(freshness=[], sourceless=True, answer_text=None).is_servable is False
        assert decision(freshness=[], sourceless=True, verdict=CacheVerdict.HIT_STALE).is_servable is False


class TestShadowAnalyticsUnaffected:
    def test_weak_token_still_counts_as_a_fresh_hit_for_measurement(self):
        # The shadow log keeps hit_fresh for weak tokens so hit-rate numbers stay
        # comparable; only the serving gate distinguishes token strength.
        weak = decision(freshness=WEAK, shadow_mode=True)
        assert weak.is_hit is True
        assert weak.is_servable is False
