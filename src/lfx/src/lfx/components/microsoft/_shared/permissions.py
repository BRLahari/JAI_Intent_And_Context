"""Permission helpers shared by Microsoft connector components and services."""

from collections.abc import Collection, Iterable

from lfx.components.microsoft._shared.errors import MISSING_PERMISSION, MicrosoftConnectorError
from lfx.components.microsoft._shared.scopes import unqualified_scope

_SCOPE_IMPLICATIONS: dict[str, frozenset[str]] = {
    "files.readwrite.all": frozenset({"files.readwrite", "files.read.all", "files.read"}),
    "files.read.all": frozenset({"files.read"}),
    "sites.readwrite.all": frozenset({"sites.read.all"}),
    "dataset.readwrite.all": frozenset({"dataset.read.all"}),
    "workspace.readwrite.all": frozenset({"workspace.read.all"}),
    # ReadWrite implies Read by Microsoft's convention, but NOT Execute: Fabric lists
    # Item.Execute.All as a sibling of Item.ReadWrite.All, and "Run On Demand Item Job"
    # requires Execute specifically. Claiming the implication made the local preflight
    # pass for fabric.run_pipeline on a connection that lacks Execute -- which matters
    # because that operation is WRITE_HIGH, so the flow burns the user's one-shot
    # confirmation token before Fabric rejects the call.
    "item.readwrite.all": frozenset({"item.read.all"}),
}


def scope_satisfies(granted: str, required: str) -> bool:
    """Return whether one granted Microsoft OAuth scope satisfies a required scope.

    Both sides are reduced to the bare permission name first. Entra echoes non-Graph
    scopes back fully qualified in some token responses and short in others, so a stored
    grant of ``https://analysis.windows.net/powerbi/api/Workspace.Read.All`` has to
    satisfy a requirement written as ``Workspace.Read.All`` -- otherwise a correctly
    consented Power BI connection reports MISSING_PERMISSION for a permission it holds.
    """
    granted_normalized = unqualified_scope(granted).lower()
    required_normalized = unqualified_scope(required).lower()
    return required_normalized == granted_normalized or required_normalized in _SCOPE_IMPLICATIONS.get(
        granted_normalized, frozenset()
    )


def has_implied_scope(granted_scopes: Collection[str], required_scope: str) -> bool:
    """Return whether any granted scope directly or implicitly satisfies the required scope."""
    return any(scope_satisfies(granted_scope, required_scope) for granted_scope in granted_scopes)


def validate_required_scopes(request_scopes: Iterable[str], granted_scopes: Iterable[str]) -> None:
    """Validate that every requested Microsoft scope is present in the granted scope set.

    Scope comparison is case-insensitive for defensive handling of persisted token metadata while
    preserving the original missing scope values in the raised error details.
    """
    requested = tuple(request_scopes)
    granted = tuple(granted_scopes)
    missing = [scope for scope in requested if not has_implied_scope(granted, scope)]
    if missing:
        raise MicrosoftConnectorError(
            code=MISSING_PERMISSION,
            message="The Microsoft connection is missing required permissions.",
            details={"missing_scopes": missing},
        )
