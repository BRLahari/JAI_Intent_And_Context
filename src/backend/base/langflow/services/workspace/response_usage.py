"""Persist elapsed response time alongside each completed workspace message."""

from datetime import datetime, timezone
from uuid import UUID

from langflow.services.database.models.message.model import MessageTable


async def record_response_elapsed(session, envelope, *, started_at):
    if envelope.get("event") != "message.completed":
        return envelope
    payload = envelope.get("payload", {})
    message_id = payload.get("id")
    if not message_id:
        return envelope
    message = await session.get(MessageTable, UUID(str(message_id)))
    if message is None:
        return envelope
    metadata = dict(message.session_metadata or {})
    if "response_elapsed_seconds" not in metadata:
        start = started_at.replace(tzinfo=timezone.utc) if started_at.tzinfo is None else started_at
        metadata["response_elapsed_seconds"] = max(0.0, (datetime.now(timezone.utc) - start).total_seconds())
        message.session_metadata = metadata
        session.add(message)
        await session.commit()
    return {**envelope, "payload": {**payload, "sessionMetadata": metadata}}
