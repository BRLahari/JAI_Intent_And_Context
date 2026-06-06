"""Small database helpers shared by Microsoft connector backend services."""

from __future__ import annotations

from contextlib import asynccontextmanager
from inspect import isawaitable
from typing import Any

from langflow.services.deps import session_scope


@asynccontextmanager
async def use_session(session: Any | None = None):
    """Use an injected session or open a backend-managed session."""
    if session is not None:
        yield session
        return
    async with session_scope() as managed_session:
        yield managed_session


async def execute(session: Any, statement: Any) -> Any:
    """Execute a statement with SQLAlchemy or SQLModel async/sync sessions."""
    result = session.exec(statement) if hasattr(session, "exec") else session.execute(statement)
    return await result if isawaitable(result) else result


async def commit_refresh(session: Any, record: Any) -> None:
    """Persist and refresh a changed record."""
    session.add(record)
    committed = session.commit()
    if isawaitable(committed):
        await committed
    refreshed = session.refresh(record)
    if isawaitable(refreshed):
        await refreshed
