from lfx.graph.schema import ResultData, RunOutputs
from lfx.log.logger import logger
from lfx.schema.data import Data
from lfx.schema.message import Message
from lfx.schema.properties import Usage


def _usage_total_contribution(usage: Usage | None) -> int:
    if usage is None:
        return 0
    if usage.total_tokens is not None:
        return usage.total_tokens
    return (usage.input_tokens or 0) + (usage.output_tokens or 0)


def add_usage(left: Usage | None, right: Usage | None) -> Usage | None:
    """Add two token usage values without losing explicit total-only usage."""
    if left is None and right is None:
        return None

    input_tokens = (left.input_tokens or 0 if left else 0) + (right.input_tokens or 0 if right else 0)
    output_tokens = (left.output_tokens or 0 if left else 0) + (right.output_tokens or 0 if right else 0)
    total_tokens = _usage_total_contribution(left) + _usage_total_contribution(right)

    if input_tokens <= 0 and output_tokens <= 0 and total_tokens <= 0:
        return None

    return Usage(input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=total_tokens)


def _get_mapping(value):
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        try:
            dumped = value.model_dump()
            if isinstance(dumped, dict):
                return dumped
        except Exception:  # noqa: BLE001
            return None
    return None


def _get_property(value, key: str):
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)


def _positive_int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float) and value > 0:
        return int(value)
    return None


def _first_positive(mapping: dict, keys: list[str]) -> int | None:
    for key in keys:
        token_count = _positive_int(mapping.get(key))
        if token_count is not None:
            return token_count
    return None


def normalize_usage(value) -> Usage | None:
    """Normalize dict/model token usage shapes into Usage."""
    if value is None:
        return None
    if isinstance(value, Usage):
        return value if (value.input_tokens or value.output_tokens or value.total_tokens) else None

    usage = _get_mapping(value)
    if not usage:
        return None

    input_tokens = _first_positive(
        usage,
        ["input_tokens", "inputTokens", "prompt_tokens", "promptTokens"],
    ) or 0
    output_tokens = _first_positive(
        usage,
        ["output_tokens", "outputTokens", "completion_tokens", "completionTokens"],
    ) or 0
    total_tokens = _first_positive(usage, ["total_tokens", "totalTokens"])
    if total_tokens is None:
        total_tokens = input_tokens + output_tokens

    if input_tokens <= 0 and output_tokens <= 0 and total_tokens <= 0:
        return None
    return Usage(input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=total_tokens)


def usage_from_message_like(value) -> Usage | None:
    """Extract properties.usage from Message, ChatOutputResponse, dict, or model-like values."""
    if value is None:
        return None

    direct_usage = normalize_usage(_get_property(value, "usage"))
    if direct_usage:
        return direct_usage

    properties = _get_property(value, "properties")
    if properties is None:
        return None
    return normalize_usage(_get_property(properties, "usage"))


def usage_from_any(value) -> Usage | None:
    """Recursively extract token usage from message-like or container values."""
    usage = usage_from_message_like(value)
    if usage:
        return usage

    if isinstance(value, dict):
        accumulated: Usage | None = None
        for child_value in value.values():
            accumulated = add_usage(accumulated, usage_from_any(child_value))
        return accumulated

    if isinstance(value, list | tuple):
        accumulated: Usage | None = None
        for child_value in value:
            accumulated = add_usage(accumulated, usage_from_any(child_value))
        return accumulated

    return None


def accumulate_token_usage_from_result_data(result_data: ResultData | None) -> Usage | None:
    """Accumulate token usage carried by a ResultData object or its chat messages."""
    if result_data is None:
        return None

    accumulated = normalize_usage(result_data.token_usage)
    accumulated = add_usage(accumulated, usage_from_any(result_data.results))
    return add_usage(accumulated, usage_from_any(result_data.messages))


def accumulate_token_usage_from_run_outputs(run_outputs: RunOutputs | list[RunOutputs] | None) -> Usage | None:
    """Accumulate token usage from one or more RunOutputs collections."""
    if run_outputs is None:
        return None

    outputs_list = run_outputs if isinstance(run_outputs, list) else [run_outputs]
    accumulated: Usage | None = None
    for run_output in outputs_list:
        if run_output is None:
            continue
        for result_data in run_output.outputs:
            accumulated = add_usage(accumulated, accumulate_token_usage_from_result_data(result_data))
    return accumulated


def build_data_from_run_outputs(run_outputs: RunOutputs) -> list[Data]:
    """Build a list of data from the given RunOutputs.

    Args:
        run_outputs (RunOutputs): The RunOutputs object containing the output data.

    Returns:
        List[Data]: A list of data built from the RunOutputs.

    """
    if not run_outputs:
        return []
    data = []
    for result_data in run_outputs.outputs:
        if result_data:
            data.extend(build_data_from_result_data(result_data))
    return data


def build_data_from_result_data(result_data: ResultData) -> list[Data]:
    """Build a list of data from the given ResultData.

    Args:
        result_data (ResultData): The ResultData object containing the result data.

    Returns:
        List[Data]: A list of data built from the ResultData.

    """
    messages = result_data.messages

    if not messages:
        return []
    data = []

    # Handle results without chat messages (calling flow)
    if not messages:
        # Result with a single record
        if isinstance(result_data.artifacts, dict):
            data.append(Data(data=result_data.artifacts))
        # List of artifacts
        elif isinstance(result_data.artifacts, list):
            for artifact in result_data.artifacts:
                # If multiple records are found as artifacts, return as-is
                if isinstance(artifact, Data):
                    data.append(artifact)
                else:
                    # Warn about unknown output type
                    logger.warning(f"Unable to build record output from unknown ResultData.artifact: {artifact}")
        # Chat or text output
        elif result_data.results:
            data.append(Data(data={"result": result_data.results}, text_key="result"))
            return data
        else:
            return []

    if isinstance(result_data.results, dict):
        for name, result in result_data.results.items():
            dataobj: Data | Message | None
            dataobj = result if isinstance(result, Message) else Data(data=result, text_key=name)

            data.append(dataobj)
    else:
        data.append(Data(data=result_data.results))
    return data


def format_flow_output_data(data: list[Data]) -> str:
    """Format the flow output data into a string.

    Args:
        data (List[Data]): The list of data to format.

    Returns:
        str: The formatted flow output data.

    """
    result = "Flow run output:\n"
    results = "\n".join([value.get_text() if hasattr(value, "get_text") else str(value) for value in data])
    return result + results
