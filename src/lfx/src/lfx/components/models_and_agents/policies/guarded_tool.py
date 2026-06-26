from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING
from uuid import uuid4

from lfx.field_typing import Tool
from lfx.log.logger import logger
from lfx.observability.workspace import GuardrailDecisionObservation, emit_guardrail_decision

if TYPE_CHECKING:
    from langchain_core.messages import ToolCall
    from toolguard.runtime.runtime import ToolguardRuntime

    from lfx.components.models_and_agents.policies.tool_invoker import ToolInvoker


_SECRET_KEY_PATTERN = (
    r"(?:api[_\s-]*key|api[_\s-]*secret|auth[_\s-]*token|access[_\s-]*token|"  # noqa: S105
    r"authorization|auth[_\s-]*header|client[_\s-]*secret|private[_\s-]*key|"
    r"[a-z0-9_\s-]*secret[a-z0-9_\s-]*key|[a-z0-9_\s-]*secret[a-z0-9_\s-]*token|"
    r"secret(?:[_\s-]*key)?|token|password|credentials?)"
)
_AUTH_HEADER_KEY_PATTERN = r"(?:authorization|auth[_\s-]*header|auth[_\s-]*token|access[_\s-]*token)"
_RUNTIME_CONTEXT_LABEL_PATTERN = (
    r"(?:prompt|prompts|args|arguments|tool[_ -]?args|tool[_ -]?input|raw[_ -]?input|"
    r"payload|raw[_ -]?payload|tool[_ -]?payload|raw[_ -]?tool[_ -]?payload|"
    r"tool[_ -]?output|raw[_ -]?output|output|result|response)"
)
_QUOTED_SECRET_VALUE_PATTERN = re.compile(
    rf"(?is)([\"']?[a-z0-9_\s-]*(?:{_SECRET_KEY_PATTERN})[a-z0-9_\s-]*[\"']?\s*[:=]\s*)([\"'])(.*?)(\2)"
)
_UNQUOTED_AUTH_SECRET_VALUE_PATTERN = re.compile(
    rf"(?i)([\"']?{_AUTH_HEADER_KEY_PATTERN}[\"']?[ \t]*[:=])([ \t]*)(?![\"'])([^\n,;}}]+)"
)
_UNQUOTED_SECRET_VALUE_PATTERN = re.compile(
    rf"(?i)([\"']?{_SECRET_KEY_PATTERN}[\"']?[ \t]*[:=])([ \t]*)(?![\"'])([^\"'\s,;}}]+)"
)
_RUNTIME_CONTEXT_TAIL_PATTERN = re.compile(rf"(?is)\b({_RUNTIME_CONTEXT_LABEL_PATTERN})(\s*[:=]\s*|\s+).*")
_MAX_OBSERVATION_MESSAGE_LENGTH = 500


def _redact_unquoted_auth_secret(match: re.Match[str]) -> str:
    key_and_delimiter = match.group(1)
    spacing = match.group(2)
    normalized_key = re.sub(r"[^a-z0-9]", "", key_and_delimiter.lower())
    if "authorization" in normalized_key and not key_and_delimiter.lstrip().startswith(("'", '"')):
        return f"{key_and_delimiter}{spacing}[REDACTED]"
    return f"{key_and_delimiter}{spacing}'[REDACTED]'"


def _sanitize_observation_message(message: object) -> str:
    """Redact obvious secret-bearing fragments before emitting workspace observations."""
    sanitized = str(message)
    sanitized = _QUOTED_SECRET_VALUE_PATTERN.sub(r"\1\2[REDACTED]\4", sanitized)
    sanitized = _UNQUOTED_AUTH_SECRET_VALUE_PATTERN.sub(_redact_unquoted_auth_secret, sanitized)
    sanitized = _UNQUOTED_SECRET_VALUE_PATTERN.sub(r"\1\2[REDACTED]", sanitized)
    sanitized = re.sub(
        r"(?i)(\b(?:auth[ _-]*token|authorization)\b|['\"]authorization['\"])([ \t]*[:=])(['\"]\[REDACTED\])",
        r"\1\2 \3",
        sanitized,
    )
    sanitized = _RUNTIME_CONTEXT_TAIL_PATTERN.sub(r"\1\2[REDACTED]", sanitized)
    if len(sanitized) > _MAX_OBSERVATION_MESSAGE_LENGTH:
        return f"{sanitized[: _MAX_OBSERVATION_MESSAGE_LENGTH - 1]}…"
    return sanitized


def _is_policy_violation_exception(exc: Exception) -> bool:
    try:
        from toolguard.runtime import PolicyViolationException
    except ImportError:
        return False

    return isinstance(exc, PolicyViolationException)


class GuardedTool(Tool):
    """A tool wrapper that applies ToolGuard policy validation before execution.

    This component requires async execution as ToolGuard operates asynchronously.
    The synchronous `run()` method is not supported and will raise NotImplementedError.
    Always use `arun()` or async invocation methods.
    """

    _orig_tool: Tool
    _tool_invoker: ToolInvoker
    _toolguard: ToolguardRuntime

    def __init__(self, tool: Tool, all_tools: list[Tool], toolguard: ToolguardRuntime):
        from lfx.components.models_and_agents.policies.tool_invoker import ToolInvoker

        super().__init__(
            name=tool.name,
            description=tool.description,
            args_schema=getattr(tool, "args_schema", None),
            return_direct=getattr(tool, "return_direct", False),
            func=self.run,
            coroutine=self.arun,
            tags=tool.tags,
            metadata=tool.metadata,
            verbose=True,
        )
        self._orig_tool = tool
        self._tool_invoker = ToolInvoker(all_tools)
        self._toolguard = toolguard

    @property
    def args(self) -> dict:
        return self._orig_tool.args

    def _parse_string_to_dict(self, value: str) -> dict:
        """Parse a string as JSON, or wrap it in a dict if parsing fails."""
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return {"input": value}

    def parse_input(self, tool_input: str | dict | ToolCall) -> dict:
        # Handle string input - try to parse as JSON, fallback to wrapped input
        if isinstance(tool_input, str):
            return self._parse_string_to_dict(tool_input)

        # Handle ToolCall dict format - extract and parse args
        if isinstance(tool_input, dict) and "args" in tool_input:
            args = tool_input["args"]
            if isinstance(args, str):
                return self._parse_string_to_dict(args)
            return args if isinstance(args, dict) else {}

        # Return dict as-is or empty dict for None/other types
        return tool_input if isinstance(tool_input, dict) else {}

    def run(self, tool_input: str | dict | ToolCall, config=None, **kwargs):
        """Synchronous execution is not supported for GuardedTool.

        ToolGuard requires async execution for policy validation. Please use the
        async version `arun()` instead, or ensure your execution context supports
        async tool invocation.

        Raises:
            NotImplementedError: Always raised as sync execution is not supported.
        """
        msg = (
            "GuardedTool does not support synchronous execution. "
            "ToolGuard requires async execution for policy validation. "
            "Please use `arun()` instead or ensure your execution context supports async tool invocation."
        )
        raise NotImplementedError(msg)

    async def arun(self, tool_input: str | dict | ToolCall, config=None, **kwargs):
        args = self.parse_input(tool_input)
        logger.debug(f"running toolguard for {self.name}")

        decision_id = f"toolguard:{self.name}:{uuid4()}"

        with self._toolguard:
            try:
                await self._toolguard.guard_toolcall(self.name, args=args, delegate=self._tool_invoker)
                await emit_guardrail_decision(
                    GuardrailDecisionObservation(
                        tool_name=self.name,
                        status="pass",
                        message=f"Policy check passed for tool `{self.name}`.",
                        policy_name=None,
                        policy_id=None,
                        component_name="Policies",
                        metadata={"toolName": self.name, "decisionId": decision_id},
                    )
                )
                return await self._orig_tool.arun(tool_input=args, config=config, **kwargs)
            except Exception as ex:
                if not _is_policy_violation_exception(ex):
                    logger.exception("Unhandled exception in class GuardedTool.arun()")
                    raise

                raw_message = str(getattr(ex, "message", str(ex)))
                sanitized_message = _sanitize_observation_message(raw_message)
                logger.debug(f"exception: {sanitized_message}")
                await emit_guardrail_decision(
                    GuardrailDecisionObservation(
                        tool_name=self.name,
                        status="failed",
                        message=sanitized_message,
                        policy_name=None,
                        policy_id=None,
                        component_name="Policies",
                        metadata={
                            "toolName": self.name,
                            "decisionId": decision_id,
                            "errorType": "PolicyViolationException",
                        },
                    )
                )
                return {
                    "ok": False,
                    "error": {
                        "type": "PolicyViolationException",
                        "code": "FAILURE",
                        "message": raw_message,
                        "retryable": True,
                    },
                }
