from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.tools import StructuredTool
from lfx.components.models_and_agents.policies.guarded_tool import GuardedTool, _sanitize_observation_message
from lfx.observability.workspace import set_workspace_observation_recorder, workspace_observation_context
from pydantic import BaseModel
from toolguard.runtime import PolicyViolationException


class Person(BaseModel):
    name: str
    age: int


def my_function(person: Person) -> str:
    """Format a person's information as a string.

    Args:
        person: A Person object containing name and age.

    Returns:
        A formatted string with the person's name and age.
    """
    return f"{person.name} is {person.age} years old"


@pytest.mark.asyncio
async def test_guarded_tool_successful_execution():
    """Test GuardedTool with successful policy validation."""
    lc_tool = StructuredTool.from_function(my_function)

    # Mock the toolguard context manager and guard_toolcall
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock()
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)

    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    # Test with dict input
    result = await guarded_tool.arun({"person": {"name": "Alice", "age": 30}})

    # Verify guard_toolcall was called
    mock_toolguard.guard_toolcall.assert_called_once()
    assert "Alice is 30 years old" in result


@pytest.mark.asyncio
async def test_guarded_tool_policy_violation():
    """Test GuardedTool when policy is violated."""
    lc_tool = StructuredTool.from_function(my_function)

    # Mock the toolguard to raise PolicyViolationException
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock(side_effect=PolicyViolationException("Age must be under 25"))
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)

    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    # Test with dict input that violates policy
    result = await guarded_tool.arun({"person": {"name": "Bob", "age": 30}})

    # Verify the error response structure
    assert result["ok"] is False
    assert result["error"]["type"] == "PolicyViolationException"
    assert result["error"]["code"] == "FAILURE"
    assert "Age must be under 25" in result["error"]["message"]
    assert result["error"]["retryable"] is True


@pytest.mark.asyncio
async def test_guarded_tool_parse_input_string():
    """Test parse_input with string input."""
    lc_tool = StructuredTool.from_function(my_function)

    # Mock the toolguard
    mock_toolguard = MagicMock()
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)

    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    # Test JSON string
    result = guarded_tool.parse_input('{"name": "Charlie", "age": 25}')
    assert result == {"name": "Charlie", "age": 25}

    # Test non-JSON string (should wrap in dict)
    result = guarded_tool.parse_input("plain text")
    assert result == {"input": "plain text"}


@pytest.mark.asyncio
async def test_guarded_tool_parse_input_toolcall():
    """Test parse_input with ToolCall dict format."""
    lc_tool = StructuredTool.from_function(my_function)

    # Mock the toolguard
    mock_toolguard = MagicMock()
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)

    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    # Test with args as JSON string
    result = guarded_tool.parse_input({"args": '{"name": "Dave", "age": 35}'})
    assert result == {"name": "Dave", "age": 35}

    # Test with args as dict
    result = guarded_tool.parse_input({"args": {"name": "Eve", "age": 40}})
    assert result == {"name": "Eve", "age": 40}

    # Test with args as non-JSON string
    result = guarded_tool.parse_input({"args": "invalid json"})
    assert result == {"input": "invalid json"}


def test_guarded_tool_run_not_implemented():
    """Test that sync run() raises NotImplementedError."""
    lc_tool = StructuredTool.from_function(my_function)

    # Mock the toolguard
    mock_toolguard = MagicMock()
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)

    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    with pytest.raises(NotImplementedError):
        guarded_tool.run({"person": {"name": "Test", "age": 20}})


class _FakeWorkspaceRecorder:
    def __init__(self):
        self.guardrail_decisions = []

    async def record_guardrail_decision(self, context, observation):
        self.guardrail_decisions.append((context, observation))

    async def record_evidence_source(self, _context, _observation):
        msg = "GuardedTool should not emit evidence observations"
        raise AssertionError(msg)


@pytest.mark.asyncio
async def test_guarded_tool_success_emits_pass_observation():
    lc_tool = StructuredTool.from_function(my_function)
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock()
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)
    recorder = _FakeWorkspaceRecorder()

    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    with workspace_observation_context(run_id="run-1"):
        async with set_workspace_observation_recorder(recorder):
            result = await guarded_tool.arun({"person": {"name": "Alice", "age": 30}})

    assert "Alice is 30 years old" in result
    assert len(recorder.guardrail_decisions) == 1
    context, observation = recorder.guardrail_decisions[0]
    assert context.run_id == "run-1"
    assert observation.tool_name == lc_tool.name
    assert observation.status == "pass"
    assert observation.message == f"Policy check passed for tool `{lc_tool.name}`."
    assert observation.component_name == "Policies"
    assert observation.policy_id is None
    assert observation.metadata["toolName"] == lc_tool.name
    assert observation.metadata["decisionId"].startswith(f"toolguard:{lc_tool.name}:")
    assert "person" not in observation.metadata


@pytest.mark.asyncio
async def test_guarded_tool_policy_violation_emits_failed_observation_and_skips_tool():
    calls = []

    def tracked_function(person: Person) -> str:
        """Track whether the original tool was executed."""
        calls.append(person)
        return f"{person.name} is {person.age} years old"

    lc_tool = StructuredTool.from_function(tracked_function)
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock(side_effect=PolicyViolationException("Age must be under 25"))
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)
    recorder = _FakeWorkspaceRecorder()

    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    with workspace_observation_context(run_id="run-2"):
        async with set_workspace_observation_recorder(recorder):
            result = await guarded_tool.arun({"person": {"name": "Bob", "age": 30}})

    assert calls == []
    assert result["ok"] is False
    assert result["error"]["type"] == "PolicyViolationException"
    assert result["error"]["message"] == "Age must be under 25"
    assert len(recorder.guardrail_decisions) == 1
    context, observation = recorder.guardrail_decisions[0]
    assert context.run_id == "run-2"
    assert observation.tool_name == lc_tool.name
    assert observation.status == "failed"
    assert observation.message == "Age must be under 25"
    assert observation.component_name == "Policies"
    assert observation.policy_id is None
    assert observation.metadata["toolName"] == lc_tool.name
    assert observation.metadata["decisionId"].startswith(f"toolguard:{lc_tool.name}:")
    assert observation.metadata["errorType"] == "PolicyViolationException"
    assert "person" not in observation.metadata


@pytest.mark.asyncio
async def test_guarded_tool_non_policy_exception_still_raises():
    lc_tool = StructuredTool.from_function(my_function)
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock(side_effect=RuntimeError("unexpected guard failure"))
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)
    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    with pytest.raises(RuntimeError, match="unexpected guard failure"):
        await guarded_tool.arun({"person": {"name": "Bob", "age": 30}})


@pytest.mark.asyncio
async def test_guarded_tool_without_workspace_context_preserves_behavior():
    lc_tool = StructuredTool.from_function(my_function)
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock()
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)
    recorder = _FakeWorkspaceRecorder()
    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    async with set_workspace_observation_recorder(recorder):
        result = await guarded_tool.arun({"person": {"name": "Alice", "age": 30}})

    assert "Alice is 30 years old" in result
    assert recorder.guardrail_decisions == []


@pytest.mark.asyncio
async def test_guarded_tool_policy_violation_preserves_raw_error_but_sanitizes_observation():
    lc_tool = StructuredTool.from_function(my_function)
    api_key_value = "sk-" + "review-secret"
    auth_token_value = "auth-token " + "with spaces"
    password_value = "p4ss" + "w0rd"
    aws_secret_value = "aws-secret " + "with punctuation!"
    quoted_value_with_spaces = "correct horse " + "battery staple!"
    authorization_value = "Bearer " + "abc.def ghi/jkl=="
    raw_message = (
        f"Policy denied. API key: {api_key_value}; auth token: '{auth_token_value}'; "
        f"'password': '{password_value}'; 'aws secret access key': '{aws_secret_value}'; "
        f'"client_secret": "{quoted_value_with_spaces}"; '
        f"'authorization': '{authorization_value}' " + ("x" * 520)
    )
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock(side_effect=PolicyViolationException(raw_message))
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)
    recorder = _FakeWorkspaceRecorder()
    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    with workspace_observation_context(run_id="run-3"):
        async with set_workspace_observation_recorder(recorder):
            result = await guarded_tool.arun({"person": {"name": "Bob", "age": 30}})

    assert result["error"]["message"] == raw_message
    assert len(recorder.guardrail_decisions) == 1
    _context, observation = recorder.guardrail_decisions[0]
    assert api_key_value not in observation.message
    assert auth_token_value not in observation.message
    assert password_value not in observation.message
    assert aws_secret_value not in observation.message
    assert quoted_value_with_spaces not in observation.message
    assert authorization_value not in observation.message
    assert "battery staple" not in observation.message
    assert "abc.def ghi" not in observation.message
    assert "aws-secret" not in observation.message
    assert "API key: [REDACTED]" in observation.message
    assert "auth token: '[REDACTED]'" in observation.message
    assert "'password': '[REDACTED]'" in observation.message
    assert "'aws secret access key': '[REDACTED]'" in observation.message
    assert '"client_secret": "[REDACTED]"' in observation.message
    assert "'authorization': '[REDACTED]'" in observation.message
    assert len(observation.message) <= 500


@pytest.mark.asyncio
async def test_guarded_tool_policy_violation_redacts_labeled_runtime_context_tail():
    lc_tool = StructuredTool.from_function(my_function)
    prompt_text = "first sentence. SSN is 123-45-6789"
    nested_payload_tail = "other raw value"
    query_text = "customer details"
    raw_message = (
        f"Policy denied prompt: {prompt_text}\n"
        "tool input =\n"
        "{\n"
        "  'person': {'name': 'Bob', 'ssn': '123'},\n"
        f"  'other': '{nested_payload_tail}',\n"
        f"  'query': '{query_text}'\n"
        "}"
    )
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock(side_effect=PolicyViolationException(raw_message))
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)
    recorder = _FakeWorkspaceRecorder()
    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    with workspace_observation_context(run_id="run-4"):
        async with set_workspace_observation_recorder(recorder):
            result = await guarded_tool.arun({"person": {"name": "Bob", "age": 30}})

    assert result["error"]["message"] == raw_message
    assert len(recorder.guardrail_decisions) == 1
    _context, observation = recorder.guardrail_decisions[0]
    assert observation.message == "Policy denied prompt: [REDACTED]"
    assert prompt_text not in observation.message
    assert nested_payload_tail not in observation.message
    assert query_text not in observation.message
    assert "SSN" not in observation.message
    assert "ssn" not in observation.message
    assert "Bob" not in observation.message


def test_sanitize_observation_message_redacts_pretty_printed_tool_input_tail():
    message = (
        "Policy denied tool input =\n{\n  'person': {'name': 'Bob', 'ssn': '123'},\n  'query': 'customer details'\n}"
    )

    sanitized = _sanitize_observation_message(message)

    assert sanitized == "Policy denied tool input =\n[REDACTED]"
    assert "Bob" not in sanitized
    assert "ssn" not in sanitized
    assert "customer details" not in sanitized


def test_sanitize_observation_message_redacts_multiline_quoted_credentials():
    private_key = "-----BEGIN PRIVATE KEY-----\nabc123\ndef456\n-----END PRIVATE KEY-----"
    message = f'Policy denied private_key: "{private_key}"; continue with remediation'

    sanitized = _sanitize_observation_message(message)

    assert sanitized == 'Policy denied private_key: "[REDACTED]"; continue with remediation'
    assert "BEGIN PRIVATE KEY" not in sanitized
    assert "abc123" not in sanitized
    assert "def456" not in sanitized


def test_sanitize_observation_message_redacts_unquoted_bearer_credentials():
    bearer_value = "Bearer abc.def.ghi"
    message = f"Policy denied Authorization: {bearer_value}; continue with remediation"

    sanitized = _sanitize_observation_message(message)

    assert sanitized == "Policy denied Authorization: [REDACTED]; continue with remediation"
    assert "Bearer" not in sanitized
    assert "abc.def.ghi" not in sanitized


def test_sanitize_observation_message_redacts_raw_tool_payload_tail():
    raw_payload_message = "Policy denied raw_tool_payload: {'query': 'customer details', 'ssn': '123'}"
    tool_payload_message = "Policy denied tool_payload={'account': '98765', 'name': 'Bob'}"

    sanitized_raw_payload = _sanitize_observation_message(raw_payload_message)
    sanitized_tool_payload = _sanitize_observation_message(tool_payload_message)

    assert sanitized_raw_payload == "Policy denied raw_tool_payload: [REDACTED]"
    assert sanitized_tool_payload == "Policy denied tool_payload=[REDACTED]"
    assert "customer details" not in sanitized_raw_payload
    assert "ssn" not in sanitized_raw_payload
    assert "98765" not in sanitized_tool_payload
    assert "Bob" not in sanitized_tool_payload


def test_sanitize_observation_message_redacts_tool_output_and_result_tails():
    output_message = "Policy denied tool output: customer SSN 123-45-6789 and account 98765"
    result_message = "Policy denied result=customer details and private answer"

    sanitized_output = _sanitize_observation_message(output_message)
    sanitized_result = _sanitize_observation_message(result_message)

    assert sanitized_output == "Policy denied tool output: [REDACTED]"
    assert sanitized_result == "Policy denied result=[REDACTED]"
    assert "123-45-6789" not in sanitized_output
    assert "account 98765" not in sanitized_output
    assert "customer details" not in sanitized_result
    assert "private answer" not in sanitized_result


@pytest.mark.asyncio
async def test_guarded_tool_repeated_decisions_have_distinct_decision_ids_without_policy_ids():
    lc_tool = StructuredTool.from_function(my_function)
    mock_toolguard = MagicMock()
    mock_toolguard.guard_toolcall = AsyncMock(side_effect=[PolicyViolationException("first attempt blocked"), None])
    mock_toolguard.__enter__ = MagicMock(return_value=mock_toolguard)
    mock_toolguard.__exit__ = MagicMock(return_value=None)
    recorder = _FakeWorkspaceRecorder()
    guarded_tool = GuardedTool(lc_tool, [lc_tool], mock_toolguard)

    with workspace_observation_context(run_id="run-4"):
        async with set_workspace_observation_recorder(recorder):
            failed_result = await guarded_tool.arun({"person": {"name": "Bob", "age": 30}})
            passed_result = await guarded_tool.arun({"person": {"name": "Alice", "age": 30}})

    assert failed_result["ok"] is False
    assert "Alice is 30 years old" in passed_result
    assert [observation.status for _context, observation in recorder.guardrail_decisions] == ["failed", "pass"]
    assert [observation.policy_id for _context, observation in recorder.guardrail_decisions] == [None, None]
    decision_ids = [observation.metadata["decisionId"] for _context, observation in recorder.guardrail_decisions]
    assert all(decision_ids)
    assert len(set(decision_ids)) == 2
    for _context, observation in recorder.guardrail_decisions:
        assert observation.metadata["toolName"] == lc_tool.name
        assert "person" not in observation.metadata


class _AllowingToolguardRuntime:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    async def guard_toolcall(self, name, *, args, delegate):  # noqa: ARG002
        return None


async def _workspace_smoke_echo_tool(probe_input: str = "workspace-smoke") -> str:
    return f"Smoke Policy Probe OK: {probe_input}"


@pytest.mark.asyncio
async def test_guarded_tool_emits_workspace_guardrail_decision_observation(monkeypatch):
    observations = []

    async def fake_emit_guardrail_decision(observation):
        observations.append(observation)

    monkeypatch.setattr(
        "lfx.components.models_and_agents.policies.guarded_tool.emit_guardrail_decision",
        fake_emit_guardrail_decision,
    )
    tool = StructuredTool.from_function(
        name="smoke_policy_probe",
        description="Return a deterministic visible result for policy smoke-flow verification.",
        coroutine=_workspace_smoke_echo_tool,
    )
    guarded_tool = GuardedTool(tool, [tool], _AllowingToolguardRuntime())

    result = await guarded_tool.arun({"probe_input": "workspace-smoke"})

    assert result == "Smoke Policy Probe OK: workspace-smoke"
    assert len(observations) == 1
    observation = observations[0]
    assert observation.tool_name == "smoke_policy_probe"
    assert observation.status == "pass"
    assert observation.component_name == "Policies"
    assert observation.metadata["toolName"] == "smoke_policy_probe"
    assert observation.metadata["decisionId"].startswith("toolguard:smoke_policy_probe:")
