"""Freshness probes: the per-source-type answer to "have you changed?".

Importing this package registers every built-in probe. Source types with no registered
probe are reported as unprobeable and their entries are never answer-eligible, so a new
kind of data source degrades to "re-run the flow" rather than to a stale answer.
"""

from __future__ import annotations

from .base import (
    FreshnessProbe,
    FreshnessResult,
    SourceRef,
    get_probe,
    is_answer_eligible,
    manifest_is_current,
    probe_all,
    register_probe,
    registered_source_types,
)
from .knowledge import KnowledgeBaseFreshnessProbe
from .sharepoint import SharePointFreshnessProbe
from .sql import SqlFreshnessProbe, UnprobeableQueryProbe

register_probe(SqlFreshnessProbe())
register_probe(UnprobeableQueryProbe())
register_probe(KnowledgeBaseFreshnessProbe())
register_probe(SharePointFreshnessProbe())

__all__ = [
    "FreshnessProbe",
    "FreshnessResult",
    "KnowledgeBaseFreshnessProbe",
    "SharePointFreshnessProbe",
    "SourceRef",
    "SqlFreshnessProbe",
    "UnprobeableQueryProbe",
    "get_probe",
    "is_answer_eligible",
    "manifest_is_current",
    "probe_all",
    "register_probe",
    "registered_source_types",
]
