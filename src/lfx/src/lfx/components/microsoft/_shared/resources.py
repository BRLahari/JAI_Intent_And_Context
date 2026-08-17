"""Token audiences for the Microsoft API families the connector talks to.

Microsoft Graph, Power BI, Fabric and Dataverse are four separate OAuth *resources*,
not four paths on one API. Entra issues an access token for exactly one resource, so a
token minted for Graph is rejected with 401 by ``api.powerbi.com`` no matter which
scopes it carries. Until this module existed the connector held one token per
connection and handed it to every adapter, which is why all 23 Power BI / Fabric /
Dataverse / Dynamics operations could not have worked in live mode.

A refresh token issued with ``offline_access`` is not itself bound to a resource: it can
be redeemed for any resource the user has already consented to for this client, by
passing that resource's scope on the refresh grant. So the fix is per-call audience
selection, not per-resource connections.

``/.default`` asks for every statically consented permission on the resource rather than
naming scopes one at a time. That is the right granularity here because per-operation
scope enforcement already happens upstream in ``invoke`` via
``validate_required_scopes`` -- asking Entra to re-litigate it per call would only add a
second, differently-worded failure for the same condition.

Graph deliberately maps to ``None``: the Graph path works today by sending no ``scope``
at all on the refresh grant, and changing a working call shape is not worth the
equivalence argument.
"""

from __future__ import annotations

from lfx.components.microsoft._shared.api_family import ApiFamily

# Resource identifiers as Entra knows them. Power BI's is a legacy audience string that
# does not match its API hostname; that is Microsoft's, not a typo.
GRAPH_RESOURCE = "https://graph.microsoft.com"
POWERBI_RESOURCE = "https://analysis.windows.net/powerbi/api"
FABRIC_RESOURCE = "https://api.fabric.microsoft.com"

DEFAULT_SCOPE_SUFFIX = "/.default"

# Dataverse is absent by design: its audience is the customer's own environment origin
# (``https://<org>.crm.dynamics.com``), so it cannot be a constant and is resolved from
# trusted connection metadata by ``resource_scope_for``.
_STATIC_RESOURCES: dict[ApiFamily, str] = {
    ApiFamily.POWERBI_REST: POWERBI_RESOURCE,
    ApiFamily.FABRIC_REST: FABRIC_RESOURCE,
}


# Which families are granted together. Consent is per Entra *application*, and Power BI
# and Fabric are one application: Fabric's Item.* permissions are published by the Power BI
# Service app, and a Power BI consent comes back carrying them qualified with the Power BI
# resource URI. So the two can -- and must -- be consented in a single request.
#
# The token audience is a separate question and stays per family: a Fabric call needs
# ``aud=https://api.fabric.microsoft.com`` even though the permission was granted under the
# Power BI URI. Conflating consent grouping with audience selection is what made a slot
# holding both components impossible to connect.
_CONSENT_GROUPS: dict[ApiFamily, ApiFamily] = {
    ApiFamily.MICROSOFT_GRAPH: ApiFamily.MICROSOFT_GRAPH,
    ApiFamily.POWERBI_REST: ApiFamily.POWERBI_REST,
    ApiFamily.FABRIC_REST: ApiFamily.POWERBI_REST,
    ApiFamily.DATAVERSE_WEB_API: ApiFamily.DATAVERSE_WEB_API,
}


def consent_family_for(api_family: ApiFamily | str) -> ApiFamily:
    """The family whose resource a consent request for ``api_family`` must be built against.

    Returns the family itself for everything except Fabric, which is consented as Power BI
    because that is the Entra application publishing its permissions.
    """
    family = _coerce(api_family)
    return _CONSENT_GROUPS.get(family, family)


def consent_group_members(consent_family: ApiFamily | str) -> tuple[ApiFamily, ...]:
    """Every family granted by the same Entra application as ``consent_family``.

    A combined Power BI + Fabric consent has to request both families' scopes, so the
    scope filter needs the whole group rather than one family's catalog.
    """
    target = consent_family_for(consent_family)
    return tuple(family for family, group in _CONSENT_GROUPS.items() if group is target)


def resource_scope_for(api_family: ApiFamily | str, *, environment_url: str | None = None) -> str | None:
    """Return the OAuth scope that mints a token for ``api_family``'s resource.

    Returns ``None`` for Microsoft Graph, meaning "send no scope and let the refresh
    grant return the token it already would have" -- the behaviour every working Graph
    operation depends on.

    Raises:
        ValueError: if a Dataverse token is requested without an environment URL. The
            caller cannot substitute a default here: pointing a Dataverse token at the
            wrong environment origin would send the customer's credentials to a host
            they did not authorize.
    """
    family = _coerce(api_family)

    if family is ApiFamily.MICROSOFT_GRAPH:
        return None

    if family is ApiFamily.DATAVERSE_WEB_API:
        origin = (environment_url or "").strip().rstrip("/")
        if not origin:
            msg = "A Dataverse token requires the environment URL from connection metadata."
            raise ValueError(msg)
        return f"{origin}{DEFAULT_SCOPE_SUFFIX}"

    resource = _STATIC_RESOURCES.get(family)
    if resource is None:
        msg = f"No token audience is registered for API family {family.value!r}."
        raise ValueError(msg)
    return f"{resource}{DEFAULT_SCOPE_SUFFIX}"


def _coerce(api_family: ApiFamily | str) -> ApiFamily:
    if isinstance(api_family, ApiFamily):
        return api_family
    try:
        return ApiFamily(str(getattr(api_family, "value", api_family)))
    except ValueError as exc:
        msg = f"Unknown Microsoft API family: {api_family!r}"
        raise ValueError(msg) from exc


__all__ = [
    "DEFAULT_SCOPE_SUFFIX",
    "FABRIC_RESOURCE",
    "GRAPH_RESOURCE",
    "POWERBI_RESOURCE",
    "consent_family_for",
    "consent_group_members",
    "resource_scope_for",
]
