"""FastAPI dependencies for RBAC endpoints."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, HTTPException, Request, Security, status
from langflow.services.auth.utils import API_KEY_NAME, api_key_header, api_key_query, get_current_user, oauth2_login
from lfx.services.deps import injectable_session_scope

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import User, UserRead
    from sqlmodel.ext.asyncio.session import AsyncSession

_API_KEY_FALLBACK_NAMES = (API_KEY_NAME, "api_key")
_API_KEY_NOT_ALLOWED_DETAIL = "API key authentication is not allowed for RBAC endpoints."
_INACTIVE_USER_DETAIL = "User account is inactive"


def _request_contains_api_key(request: Request) -> bool:
    """Return whether the request explicitly includes any API key credential."""
    return any(name in request.headers or name in request.query_params for name in _API_KEY_FALLBACK_NAMES)


async def get_current_active_rbac_user(
    request: Request,
    token: Annotated[str | None, Security(oauth2_login)],
    query_param: Annotated[str | None, Security(api_key_query)],
    header_param: Annotated[str | None, Security(api_key_header)],
    db: AsyncSession = Depends(injectable_session_scope),
) -> User | UserRead:
    """Resolve an active RBAC user from browser/session access-token authentication only.

    RBAC endpoints intentionally reject API-key authentication, including the regular
    Langflow ``x-api-key`` header/query security schemes and the legacy ``api_key``
    fallback name used by some auth helpers. This prevents a request from falling
    back to API-key authentication when an access token is missing or invalid.
    """
    if _request_contains_api_key(request) or query_param is not None or header_param is not None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_API_KEY_NOT_ALLOWED_DETAIL)

    user = await get_current_user(token, None, None, db)
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_INACTIVE_USER_DETAIL)
    return user
