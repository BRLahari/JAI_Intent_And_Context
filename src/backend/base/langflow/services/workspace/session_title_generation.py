"""AI-generated display title support for Agent Workspace sessions."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlparse

from langchain_core.messages import HumanMessage, SystemMessage
from lfx.base.models.unified_models import get_language_model_options, get_llm
from lfx.log.logger import logger
from sqlalchemy import func, or_
from sqlmodel import select

from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.models.workspace import WorkspaceRun, WorkspaceRunEvent

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

    from langflow.services.database.models.user.model import User
    from langflow.services.workspace.schemas import WorkspaceSessionDisplayTitleGenerationRequest

TitleGenerationStatus = Literal["updated", "skipped", "failed"]
_USER_ACTOR_NAMES = {"user", "human", "you"}
TitleGenerationReason = Literal[
    "disabled",
    "missing_model",
    "model_unavailable",
    "not_first_user_message",
    "manual_title_exists",
    "unsafe_output",
    "provider_error",
    "already_attempted",
]

_MAX_GENERATED_TITLE_LENGTH = 60
_MAX_ATTACHMENT_FILENAME_LENGTH = 120
_MAX_TITLE_PROMPT_ATTACHMENTS = 10
_DEFAULT_TITLE_PLACEHOLDERS = {"default session", "untitled run", "new run"}
_TITLE_SYSTEM_PROMPT = """Generate a concise title for this chat session based on the user's first message.

Rules:
- Use the same language as the user's message.
- Chinese: 4-12 Chinese characters.
- English: 2-6 words.
- No quotes.
- No Markdown.
- No emoji.
- No trailing punctuation.
- Do not include secrets, API keys, tokens, emails, phone numbers, or long IDs.
- Output only the title."""
_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
_LONG_ID_RE = re.compile(r"\b(?:[A-Za-z0-9_-]{24,}|[0-9a-f]{8}-[0-9a-f-]{27,})\b", re.IGNORECASE)
_SECRET_RE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|(?:api[_-]?key|token|secret|password)\s*[:=])", re.IGNORECASE)
_SECRET_METADATA_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{12,}|(?:api[_-]?key|token|secret|password)\s*[:=]\s*[^;\s,)]+)",
    re.IGNORECASE,
)
_WORKSPACE_STORED_ATTACHMENT_BASENAME_RE = re.compile(
    r"^(?:workspace-run-[0-9a-f-]{36}|workspace-shared-upload)-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_(?P<name>.+)$",
    re.IGNORECASE,
)
_MARKDOWN_MARKERS_RE = re.compile(r"[`*_#>~]+")
_TRAILING_PUNCTUATION_RE = re.compile(r"[\s\u3002.!\uff01?\uff1f,\uff0c;\uff1b:\uff1a\u3001]+$")


@dataclass(slots=True)
class WorkspaceSessionTitleGenerationResult:
    """Structured result for optional session display-title generation."""

    status: TitleGenerationStatus
    reason: TitleGenerationReason | None = None
    title: str | None = None
    event: WorkspaceRunEvent | None = None


class WorkspaceSessionTitleGenerationService:
    """Generate and persist AI display titles for Agent Workspace sessions."""

    @classmethod
    async def generate_for_first_user_message(
        cls,
        *,
        session: AsyncSession,
        current_user: User,
        run: WorkspaceRun,
        first_user_message: MessageTable,
        request: WorkspaceSessionDisplayTitleGenerationRequest | None,
    ) -> WorkspaceSessionTitleGenerationResult:
        """Generate a title for a run-backed session without failing the caller.

        Args:
            session: Database session used to read/write workspace state.
            current_user: User whose model availability should be used.
            run: Workspace run representing the persisted session.
            first_user_message: Candidate first user message for this session.
            request: Optional title-generation model selection.

        Returns:
            A structured result describing update, skip, or failure reason.
        """
        try:
            return await cls._generate_for_first_user_message(
                session=session,
                current_user=current_user,
                run=run,
                first_user_message=first_user_message,
                request=request,
            )
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(
                f"Workspace session title generation failed for run_id={run.id}, "
                f"message_id={first_user_message.id}: {exc!s}"
            )
            return WorkspaceSessionTitleGenerationResult(status="failed", reason="provider_error")

    @classmethod
    async def _generate_for_first_user_message(
        cls,
        *,
        session: AsyncSession,
        current_user: User,
        run: WorkspaceRun,
        first_user_message: MessageTable,
        request: WorkspaceSessionDisplayTitleGenerationRequest | None,
    ) -> WorkspaceSessionTitleGenerationResult:
        metadata = run.metadata_json or {}
        if not request or not request.enabled:
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="disabled")
        if not request.provider or not request.name:
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="missing_model")
        if cls._has_manual_display_title(metadata):
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="manual_title_exists")
        if metadata.get("display_title_generation_message_id") or metadata.get("display_title_generation_attempted_at"):
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="already_attempted")
        if not await cls._is_first_user_message(session, run, first_user_message, current_user):
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="not_first_user_message")

        selected_model = cls._find_available_model(
            current_user=current_user, provider=request.provider, name=request.name
        )
        if selected_model is None:
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="model_unavailable")

        try:
            llm = get_llm(model=[selected_model], user_id=current_user.id, stream=False)
        except Exception as exc:  # noqa: BLE001
            await logger.awarning(
                f"Workspace session title model unavailable for run_id={run.id}, "
                f"message_id={first_user_message.id}: {exc!s}"
            )
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="model_unavailable")

        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        try:
            raw_title = await cls._invoke_llm(llm, first_user_message.text, files=first_user_message.files)
        except Exception as exc:  # noqa: BLE001
            await cls._record_attempt(
                session=session,
                run=run,
                message=first_user_message,
                provider=request.provider,
                name=request.name,
                attempted_at=now_iso,
            )
            await logger.awarning(
                f"Workspace session title provider failed for run_id={run.id}, "
                f"message_id={first_user_message.id}: {exc!s}"
            )
            return WorkspaceSessionTitleGenerationResult(status="failed", reason="provider_error")
        title = cls.sanitize_title(raw_title)
        if title is None:
            await cls._record_attempt(
                session=session,
                run=run,
                message=first_user_message,
                provider=request.provider,
                name=request.name,
                attempted_at=now_iso,
            )
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="unsafe_output")

        locked_run = await cls._get_run_for_update(session, run.id)
        if locked_run is None:
            return WorkspaceSessionTitleGenerationResult(status="failed", reason="provider_error")
        metadata = locked_run.metadata_json or {}
        if cls._has_manual_display_title(metadata):
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="manual_title_exists")
        if metadata.get("display_title_generation_message_id") or metadata.get("display_title_generation_attempted_at"):
            return WorkspaceSessionTitleGenerationResult(status="skipped", reason="already_attempted")
        locked_run.title = title
        locked_run.metadata_json = {
            **metadata,
            "display_title": title,
            "display_title_source": "ai",
            "display_title_model": {"provider": request.provider, "name": request.name},
            "display_title_generated_at": now_iso,
            "display_title_generation_attempted_at": now_iso,
            "display_title_generation_message_id": str(first_user_message.id),
        }
        locked_run.updated_at = now
        session.add(locked_run)
        title_event = WorkspaceRunEvent(
            run_id=locked_run.id,
            sequence=await cls._next_event_sequence(session, locked_run.id),
            event_type="session.renamed",
            actor="system",
            summary="Workspace session title generated",
            payload_json={
                "session": {
                    "id": locked_run.session_id,
                    "title": title,
                    "agentName": cls._session_agent_name(
                        locked_run.metadata_json, first_user_message.session_metadata
                    ),
                    "timeLabel": "—",
                    "runId": str(locked_run.id),
                    "isDefault": cls._is_default_session(locked_run),
                },
                "source": "ai",
                "model": {"provider": request.provider, "name": request.name},
                "session_id": locked_run.session_id,
                "title": title,
            },
        )
        session.add(title_event)
        await session.commit()
        await session.refresh(locked_run)
        await session.refresh(title_event)
        return WorkspaceSessionTitleGenerationResult(status="updated", title=title, event=title_event)

    @staticmethod
    def _metadata_text(metadata: dict[str, Any] | None, *keys: str, default: str = "—") -> str:
        if not isinstance(metadata, dict):
            return default
        for key in keys:
            value = metadata.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return default

    @classmethod
    def _session_agent_name(
        cls, run_metadata: dict[str, Any] | None, message_metadata: dict[str, Any] | None
    ) -> str:
        run_agent_name = cls._metadata_text(run_metadata, "agent_name", "agentName", default="")
        if run_agent_name:
            return run_agent_name
        return cls._metadata_text(message_metadata, "agent_name", "agentName")

    @staticmethod
    def _is_default_session(run: WorkspaceRun) -> bool:
        metadata = run.metadata_json or {}
        return bool(run.session_id and run.session_id == str(run.flow_id) and metadata.get("source_flow_id"))

    @classmethod
    async def _record_attempt(
        cls,
        *,
        session: AsyncSession,
        run: WorkspaceRun,
        message: MessageTable,
        provider: str,
        name: str,
        attempted_at: str,
    ) -> None:
        locked_run = await cls._get_run_for_update(session, run.id)
        if locked_run is None:
            return
        metadata = locked_run.metadata_json or {}
        if cls._has_manual_display_title(metadata) or metadata.get("display_title_generation_attempted_at"):
            return
        locked_run.metadata_json = {
            **metadata,
            "display_title_model": {"provider": provider, "name": name},
            "display_title_generation_attempted_at": attempted_at,
            "display_title_generation_message_id": str(message.id),
        }
        session.add(locked_run)
        await session.commit()

    @staticmethod
    async def _get_run_for_update(session: AsyncSession, run_id: Any) -> WorkspaceRun | None:
        statement = select(WorkspaceRun).where(WorkspaceRun.id == run_id).with_for_update()
        return (await session.exec(statement)).first()

    @staticmethod
    def _has_manual_display_title(metadata: dict[str, Any]) -> bool:
        display_title = metadata.get("display_title") or metadata.get("displayTitle")
        source = metadata.get("display_title_source") or metadata.get("displayTitleSource")
        return bool(display_title) and source != "ai"

    @staticmethod
    def _normalize_model_identity(value: Any) -> str:
        return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())

    @classmethod
    def _provider_candidates(cls, option: dict[str, Any]) -> set[str]:
        candidates = {option.get("provider"), option.get("category")}
        provider_id = option.get("provider_id") or option.get("providerId")
        if provider_id is None:
            provider = option.get("provider")
            if isinstance(provider, str):
                provider_id = provider.replace(" ", "_").casefold()
        candidates.add(provider_id)
        metadata = option.get("metadata")
        if isinstance(metadata, dict):
            candidates.update(
                {
                    metadata.get("provider"),
                    metadata.get("provider_id"),
                    metadata.get("providerId"),
                    metadata.get("category"),
                }
            )
        return {cls._normalize_model_identity(candidate) for candidate in candidates if candidate}

    @classmethod
    def _find_available_model(cls, *, current_user: User, provider: str, name: str) -> dict[str, Any] | None:
        normalized_provider = cls._normalize_model_identity(provider)
        normalized_name = cls._normalize_model_identity(name)
        options = get_language_model_options(user_id=current_user.id)
        return next(
            (
                option
                for option in options
                if normalized_provider in cls._provider_candidates(option)
                and cls._normalize_model_identity(option.get("name")) == normalized_name
            ),
            None,
        )

    @classmethod
    async def _is_first_user_message(
        cls, session: AsyncSession, run: WorkspaceRun, message: MessageTable, current_user: User
    ) -> bool:
        if message.session_id != run.session_id or message.flow_id != run.flow_id:
            return False
        if not cls._is_user_authored_message(message):
            return False
        if not cls._message_belongs_to_current_user(message, current_user):
            return False

        statement = (
            select(MessageTable)
            .where(
                MessageTable.flow_id == run.flow_id,
                MessageTable.session_id == run.session_id,
                MessageTable.timestamp <= message.timestamp,
                cls._user_authored_message_filter(),
            )
            .order_by(MessageTable.timestamp, MessageTable.id)
        )
        prior_candidates = (await session.exec(statement)).all()
        return not any(
            candidate.id != message.id
            and cls._is_message_before(candidate, message)
            and cls._message_belongs_to_current_user(candidate, current_user)
            for candidate in prior_candidates
        )

    @staticmethod
    def _user_authored_message_filter() -> Any:
        return or_(
            func.lower(func.trim(MessageTable.sender)).in_(_USER_ACTOR_NAMES),
            func.lower(func.trim(MessageTable.sender_name)).in_(_USER_ACTOR_NAMES),
        )

    @staticmethod
    def _is_user_authored_message(message: MessageTable) -> bool:
        for value in (message.sender, message.sender_name):
            if isinstance(value, str) and value.strip().casefold() in _USER_ACTOR_NAMES:
                return True
        return False

    @staticmethod
    def _message_belongs_to_current_user(message: MessageTable, current_user: User) -> bool:
        metadata = message.session_metadata
        if not isinstance(metadata, dict):
            return True
        explicit_user_id = metadata.get("user_id") or metadata.get("userId")
        if explicit_user_id in (None, ""):
            return True
        return str(explicit_user_id) == str(current_user.id)

    @staticmethod
    def _is_message_before(candidate: MessageTable, current: MessageTable) -> bool:
        candidate_timestamp = candidate.timestamp
        current_timestamp = current.timestamp
        if candidate_timestamp != current_timestamp:
            return candidate_timestamp < current_timestamp
        return str(candidate.id) < str(current.id)

    @staticmethod
    async def _next_event_sequence(session: AsyncSession, run_id) -> int:
        statement = select(func.max(WorkspaceRunEvent.sequence)).where(WorkspaceRunEvent.run_id == run_id)
        max_sequence = (await session.exec(statement)).one()
        return int(max_sequence or 0) + 1

    @classmethod
    async def _invoke_llm(cls, llm: Any, user_text: str, files: list[Any] | None = None) -> str:
        messages = [
            SystemMessage(content=_TITLE_SYSTEM_PROMPT),
            HumanMessage(content=cls._build_human_prompt(user_text, files)),
        ]
        if hasattr(llm, "ainvoke"):
            response = await llm.ainvoke(messages)
        else:
            response = llm.invoke(messages)
        content = getattr(response, "content", response)
        if isinstance(content, list):
            content = " ".join(str(item.get("text", item)) if isinstance(item, dict) else str(item) for item in content)
        return str(content)

    @classmethod
    def _build_human_prompt(cls, user_text: str, files: list[Any] | None = None) -> str:
        safe_attachments = cls._safe_attachment_metadata(files)
        if not safe_attachments:
            return user_text
        attachment_lines = [f"- {attachment}" for attachment in safe_attachments]
        return "\n".join(
            ["User message:", user_text, "", f"Attachments ({len(safe_attachments)}):", *attachment_lines]
        )

    @classmethod
    def _safe_attachment_metadata(cls, files: list[Any] | None = None) -> list[str]:
        if not files:
            return []
        safe_files: list[str] = []
        for file_item in files[:_MAX_TITLE_PROMPT_ATTACHMENTS]:
            filename, mime_type = cls._attachment_filename_and_mime(file_item)
            safe_filename = cls._sanitize_attachment_filename(filename)
            if not safe_filename:
                continue
            safe_mime_type = cls._sanitize_attachment_mime_type(mime_type)
            safe_files.append(f"{safe_filename} ({safe_mime_type})" if safe_mime_type else safe_filename)
        return safe_files

    @staticmethod
    def _attachment_filename_and_mime(file_item: Any) -> tuple[str | None, str | None]:
        if isinstance(file_item, str):
            return file_item, None
        if isinstance(file_item, dict):
            filename = (
                file_item.get("filename")
                or file_item.get("file_name")
                or file_item.get("name")
                or file_item.get("basename")
            )
            mime_type = file_item.get("mime_type") or file_item.get("mimeType") or file_item.get("content_type")
            return (str(filename) if filename else None, str(mime_type) if mime_type else None)
        filename = (
            getattr(file_item, "filename", None)
            or getattr(file_item, "file_name", None)
            or getattr(file_item, "name", None)
            or getattr(file_item, "basename", None)
        )
        mime_type = (
            getattr(file_item, "mime_type", None)
            or getattr(file_item, "mimeType", None)
            or getattr(file_item, "content_type", None)
        )
        return (str(filename) if filename else None, str(mime_type) if mime_type else None)

    @classmethod
    def _sanitize_attachment_mime_type(cls, mime_type: str | None) -> str | None:
        if not mime_type:
            return None
        sanitized = "".join(char for char in str(mime_type) if char.isprintable() and char not in {"\x7f"})
        sanitized = cls._redact_sensitive_metadata(sanitized).strip()
        return sanitized[:_MAX_ATTACHMENT_FILENAME_LENGTH].rstrip() or None

    @staticmethod
    def _redact_sensitive_metadata(value: str) -> str:
        redacted = _SECRET_METADATA_RE.sub("[REDACTED]", value)
        redacted = _EMAIL_RE.sub("[REDACTED]", redacted)
        redacted = _PHONE_RE.sub("[REDACTED]", redacted)
        redacted = _LONG_ID_RE.sub("[REDACTED]", redacted)
        return redacted

    @classmethod
    def _sanitize_attachment_filename(cls, filename: str | None) -> str | None:
        if not filename:
            return None
        normalized = str(filename).replace("\\", "/")
        parsed = urlparse(normalized)
        is_windows_drive_path = len(parsed.scheme) == 1 and normalized[1:3] == ":/"
        if parsed.scheme and not is_windows_drive_path:
            return None
        basename = os.path.basename(normalized).split("?", 1)[0].split("#", 1)[0]
        stored_attachment_match = _WORKSPACE_STORED_ATTACHMENT_BASENAME_RE.match(basename)
        if stored_attachment_match:
            basename = stored_attachment_match.group("name")
        basename = "".join(char for char in basename if char.isprintable() and char not in {"\x7f"})
        stem, extension = os.path.splitext(basename)
        basename = f"{cls._redact_sensitive_metadata(stem)}{extension}"
        basename = basename.strip().strip(".")
        if not basename:
            return None
        return basename[:_MAX_ATTACHMENT_FILENAME_LENGTH].rstrip() or None

    @staticmethod
    def sanitize_title(raw_title: str | None) -> str | None:
        if not raw_title:
            return None
        title = str(raw_title).strip()
        title = re.sub(r"^```(?:\w+)?|```$", "", title).strip()
        title = title.strip("\"'\u201c\u201d\u2018\u2019 ")
        title = _MARKDOWN_MARKERS_RE.sub("", title)
        title = " ".join(title.split())
        title = _TRAILING_PUNCTUATION_RE.sub("", title).strip()
        if len(title) > _MAX_GENERATED_TITLE_LENGTH:
            title = title[:_MAX_GENERATED_TITLE_LENGTH].rstrip()
        if not title or title.lower() in _DEFAULT_TITLE_PLACEHOLDERS:
            return None
        if _EMAIL_RE.search(title) or _PHONE_RE.search(title) or _LONG_ID_RE.search(title) or _SECRET_RE.search(title):
            return None
        return title or None
