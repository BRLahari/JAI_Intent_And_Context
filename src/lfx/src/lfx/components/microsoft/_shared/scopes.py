"""Canonical Microsoft connector OAuth scope catalog.

Scopes are grouped by the resource that owns them because a bare scope name is not
globally unique: Power BI and Fabric both publish ``Workspace.Read.All``, and they mean
different things. Entra resolves the ambiguity by resource-qualifying the scope at
consent time -- ``https://analysis.windows.net/powerbi/api/Workspace.Read.All`` -- so the
catalog has to carry the owning resource alongside the name.

This was previously one flat tuple in which ``Workspace.Read.All`` and
``user_impersonation`` sat next to ``Mail.Read`` as though all three were Graph scopes.
Consent built from that list cannot succeed: Entra rejects an authorization request whose
scopes span more than one resource, and the non-Graph names do not exist on Graph to
begin with.
"""

from __future__ import annotations

from lfx.components.microsoft._shared.api_family import ApiFamily
from lfx.components.microsoft._shared.resources import (
    FABRIC_RESOURCE,
    GRAPH_RESOURCE,
    POWERBI_RESOURCE,
)

REQUIRED_BASE_SCOPES: tuple[str, ...] = ("offline_access", "User.Read")

# Scopes owned by no API. Only these may cross into another resource's consent request:
# Entra allows the OIDC scopes alongside a single resource's permissions, and nothing else.
#
# `User.Read` is deliberately NOT here even though it is a "base" scope. It is a Microsoft
# Graph permission, so sending it bare into a Power BI consent makes that request span two
# resources, which Entra rejects wholesale with AADSTS28000 -- the exact failure this
# module exists to prevent.
OIDC_SCOPES: tuple[str, ...] = ("offline_access", "openid", "profile", "email")

GRAPH_SCOPES: tuple[str, ...] = (
    "offline_access",
    "User.Read",
    "Mail.Read",
    "Mail.ReadWrite",
    "Mail.Send",
    "Calendars.Read",
    "Calendars.ReadWrite",
    "Sites.Read.All",
    "Sites.ReadWrite.All",
    "Files.Read",
    "Files.ReadWrite",
    "Files.Read.All",
    "Files.ReadWrite.All",
    "Tasks.Read",
    "Tasks.ReadWrite",
    "Team.ReadBasic.All",
    "Channel.ReadBasic.All",
    "Chat.Read",
    "ChannelMessage.Send",
    "ChatMessage.Send",
    "Group.Read.All",
    "Group.ReadWrite.All",
    "Planner.Read.All",
    "Planner.ReadWrite.All",
    "Bookings.Read.All",
    "Bookings.Manage.All",
)

POWERBI_SCOPES: tuple[str, ...] = (
    "Workspace.Read.All",
    "Report.Read.All",
    "Dataset.Read.All",
    "Dataset.ReadWrite.All",
)

# Fabric's delegated permissions are item- and workspace-shaped. There is no
# ``Fabric.Read.All`` -- the catalog claimed one, so every Fabric operation asked consent
# for a permission Entra cannot grant.
FABRIC_SCOPES: tuple[str, ...] = (
    "Workspace.Read.All",
    "Workspace.ReadWrite.All",
    "Item.Read.All",
    "Item.ReadWrite.All",
    "Item.Execute.All",
)

# Dataverse exposes a single delegated permission and scopes it to the environment
# origin, so the qualified form can only be built once that origin is known.
DATAVERSE_SCOPES: tuple[str, ...] = ("user_impersonation",)

SCOPES_BY_API_FAMILY: dict[ApiFamily, tuple[str, ...]] = {
    ApiFamily.MICROSOFT_GRAPH: GRAPH_SCOPES,
    ApiFamily.POWERBI_REST: POWERBI_SCOPES,
    ApiFamily.FABRIC_REST: FABRIC_SCOPES,
    ApiFamily.DATAVERSE_WEB_API: DATAVERSE_SCOPES,
}

_RESOURCE_PREFIXES: dict[ApiFamily, str] = {
    ApiFamily.POWERBI_REST: POWERBI_RESOURCE,
    ApiFamily.FABRIC_REST: FABRIC_RESOURCE,
}


def resource_prefix_for(api_family: ApiFamily | str, *, environment_url: str | None = None) -> str:
    """The resource URI that owns ``api_family``'s permissions, Graph included.

    Graph is present here even though Graph scopes are never *sent* qualified, because
    Entra sometimes echoes them back qualified in a token's ``scope`` claim. Deciding
    which resource a stored grant belongs to needs Graph's prefix as much as any other's.
    """
    family = _coerce(api_family)
    if family is ApiFamily.MICROSOFT_GRAPH:
        return GRAPH_RESOURCE
    if family is ApiFamily.DATAVERSE_WEB_API:
        origin = (environment_url or "").strip().rstrip("/")
        if not origin:
            msg = "Resolving the Dataverse resource prefix requires the environment URL."
            raise ValueError(msg)
        return origin
    prefix = _RESOURCE_PREFIXES.get(family)
    if prefix is None:
        msg = f"No resource prefix is registered for API family {family.value!r}."
        raise ValueError(msg)
    return prefix


# Retained as the union of every approved scope name across resources. Callers that only
# need "is this name one we allow at all" keep working; callers deciding what to send to
# Entra must qualify first, because this set cannot tell Power BI's Workspace.Read.All
# from Fabric's.
APPROVED_MICROSOFT_SCOPES: tuple[str, ...] = tuple(
    dict.fromkeys(scope for scopes in SCOPES_BY_API_FAMILY.values() for scope in scopes)
)

APPROVED_MICROSOFT_SCOPE_SET: frozenset[str] = frozenset(APPROVED_MICROSOFT_SCOPES)

# Graph is included so a Graph-qualified grant reduces to its bare name here rather than
# falling through to the generic https:// branch below.
ALL_RESOURCE_PREFIXES: tuple[str, ...] = (POWERBI_RESOURCE, FABRIC_RESOURCE, GRAPH_RESOURCE)


def resource_qualified_scope(
    api_family: ApiFamily | str,
    scope: str,
    *,
    environment_url: str | None = None,
) -> str:
    """Return ``scope`` in the form Entra accepts for its owning resource.

    Graph scopes are returned unchanged -- Graph is the default resource, and qualifying
    them would needlessly change consent requests that work today. The OIDC scopes are
    returned unchanged for every resource: they are owned by no API, and prefixing one
    makes the whole request invalid.

    Only ``OIDC_SCOPES`` gets that exemption, not ``REQUIRED_BASE_SCOPES``. The two differ
    by ``User.Read``, which is a Microsoft Graph permission -- exempting it let a bare
    Graph scope into a Power BI consent, which Entra rejects with AADSTS28000 because the
    request then spans two resources.
    """
    family = _coerce(api_family)
    if scope in OIDC_SCOPES or family is ApiFamily.MICROSOFT_GRAPH:
        return scope

    if family is ApiFamily.DATAVERSE_WEB_API:
        origin = (environment_url or "").strip().rstrip("/")
        if not origin:
            msg = "Qualifying a Dataverse scope requires the environment URL."
            raise ValueError(msg)
        return f"{origin}/{scope}"

    prefix = _RESOURCE_PREFIXES.get(family)
    if prefix is None:
        msg = f"No resource prefix is registered for API family {family.value!r}."
        raise ValueError(msg)
    return f"{prefix}/{scope}"


def unqualified_scope(scope: str) -> str:
    """Strip a resource prefix from a scope, returning the bare permission name.

    Entra is inconsistent about which form it echoes back in a token's ``scope`` claim --
    short for some resources, fully qualified for others -- so stored grant records have
    to be compared with the prefix removed rather than trusted to match verbatim.
    """
    candidate = str(scope).strip()
    for prefix in ALL_RESOURCE_PREFIXES:
        if candidate.startswith(f"{prefix}/"):
            return candidate[len(prefix) + 1 :]
    # Dataverse prefixes are per-tenant origins, so they cannot be matched from a fixed
    # list. Any https:// scope is resource-qualified by construction; take the last
    # segment, which is the permission name.
    if candidate.startswith("https://") and "/" in candidate[len("https://") :]:
        return candidate.rsplit("/", maxsplit=1)[-1]
    return candidate


def _coerce(api_family: ApiFamily | str) -> ApiFamily:
    if isinstance(api_family, ApiFamily):
        return api_family
    try:
        return ApiFamily(str(getattr(api_family, "value", api_family)))
    except ValueError as exc:
        msg = f"Unknown Microsoft API family: {api_family!r}"
        raise ValueError(msg) from exc


__all__ = [
    "ALL_RESOURCE_PREFIXES",
    "APPROVED_MICROSOFT_SCOPES",
    "APPROVED_MICROSOFT_SCOPE_SET",
    "DATAVERSE_SCOPES",
    "FABRIC_SCOPES",
    "GRAPH_SCOPES",
    "POWERBI_SCOPES",
    "REQUIRED_BASE_SCOPES",
    "SCOPES_BY_API_FAMILY",
    "resource_qualified_scope",
    "unqualified_scope",
]
