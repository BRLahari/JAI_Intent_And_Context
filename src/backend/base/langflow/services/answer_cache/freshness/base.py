"""The generic freshness contract.

The cache layer deliberately knows nothing about SQL, SharePoint, or knowledge bases.
It knows only that a run read N sources, and it asks each source the same question:
*have you changed since the token I recorded?*

Adding a new kind of data source therefore means registering one probe, not touching
the cache. That is what keeps this usable for every flow rather than just the one it
was first written for.

The registry fails closed. An unregistered ``source_type`` yields ``probed=False``,
which marks the whole entry answer-ineligible: we cannot prove the answer is still
true, so we never serve it as one. It may still contribute a reusable plan.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from lfx.log.logger import logger

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import User


@dataclass(frozen=True, slots=True)
class SourceRef:
    """One data source a run actually read, as recorded in the cache manifest."""

    source_type: str
    resource_id: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "resource_id": self.resource_id,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> SourceRef:
        return cls(
            source_type=str(payload.get("source_type") or ""),
            resource_id=str(payload.get("resource_id") or ""),
            metadata=payload.get("metadata") or {},
        )


@dataclass(frozen=True, slots=True)
class FreshnessResult:
    """The outcome of asking one source whether it has moved."""

    source_type: str
    resource_id: str
    version_token: str | None = None
    probed: bool = False
    """False when no probe is registered, or the probe could not reach the source."""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "resource_id": self.resource_id,
            "version_token": self.version_token,
            "probed": self.probed,
            "error": self.error,
        }


@runtime_checkable
class FreshnessProbe(Protocol):
    """Answers "what version is this source at right now?" cheaply and without an LLM."""

    source_types: tuple[str, ...]

    async def current_version(self, ref: SourceRef, *, user: User | None = None) -> str | None:
        """Return an opaque version token, or ``None`` if it cannot be determined.

        The token only has to change when the underlying data changes; it is compared
        for equality and never parsed. A row count plus a max timestamp is a perfectly
        good token, and so is an HTTP ETag.
        """
        ...


_REGISTRY: dict[str, FreshnessProbe] = {}


def register_probe(probe: FreshnessProbe) -> None:
    """Register ``probe`` for every source type it declares."""
    for source_type in probe.source_types:
        _REGISTRY[source_type.strip().lower()] = probe


def get_probe(source_type: str) -> FreshnessProbe | None:
    return _REGISTRY.get((source_type or "").strip().lower())


def registered_source_types() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


async def _probe_one(ref: SourceRef, user: User | None) -> FreshnessResult:
    probe = get_probe(ref.source_type)
    if probe is None:
        return FreshnessResult(
            source_type=ref.source_type,
            resource_id=ref.resource_id,
            probed=False,
            error="no_registered_probe",
        )
    try:
        token = await probe.current_version(ref, user=user)
    except Exception as exc:  # noqa: BLE001
        # A probe failure must never fail the run, and must never look like freshness.
        await logger.awarning(f"Answer cache freshness probe failed for {ref.source_type}: {exc!s}")
        return FreshnessResult(
            source_type=ref.source_type,
            resource_id=ref.resource_id,
            probed=False,
            error="probe_error",
        )
    return FreshnessResult(
        source_type=ref.source_type,
        resource_id=ref.resource_id,
        version_token=token,
        probed=token is not None,
        error=None if token is not None else "no_version_token",
    )


async def probe_all(refs: list[SourceRef], *, user: User | None = None) -> list[FreshnessResult]:
    """Probe every source concurrently. Never raises."""
    if not refs:
        return []
    return list(await asyncio.gather(*(_probe_one(ref, user) for ref in refs)))


def is_answer_eligible(results: list[FreshnessResult]) -> bool:
    """True only when every source could actually be verified.

    An entry with zero sources is not eligible either: a run that recorded no evidence
    tells us nothing about what its answer depended on, so we cannot claim it is still
    valid.
    """
    return bool(results) and all(result.probed for result in results)


def manifest_is_current(
    recorded: list[dict[str, Any]],
    observed: list[FreshnessResult],
) -> bool:
    """Compare a stored manifest against a fresh probe pass.

    Every recorded source must have been re-probed successfully and returned the same
    token. Any addition, removal, failure, or drift means the answer is not reusable.
    """
    if not recorded or not observed:
        return False

    observed_by_key = {(r.source_type, r.resource_id): r for r in observed}
    if len(observed_by_key) != len(recorded):
        return False

    for entry in recorded:
        ref = SourceRef.from_dict(entry)
        result = observed_by_key.get((ref.source_type, ref.resource_id))
        recorded_token = entry.get("version_token")
        if result is None or not result.probed or recorded_token is None:
            return False
        if result.version_token != recorded_token:
            return False
    return True
