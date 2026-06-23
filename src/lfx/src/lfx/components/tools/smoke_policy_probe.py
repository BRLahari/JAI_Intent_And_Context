from __future__ import annotations

from pydantic import BaseModel, Field

from lfx.base.langchain_utilities.model import LCToolComponent
from lfx.field_typing import Tool  # noqa: TC001 - Component introspection resolves return type hints at runtime.
from lfx.inputs.inputs import MessageTextInput
from lfx.schema.data import Data


class SmokePolicyProbe(LCToolComponent):
    """Deterministic probe tool used by smoke flows that exercise policy wiring."""

    display_name = "Smoke Policy Probe"
    description = "Returns a deterministic probe result for Workspace runtime smoke tests."
    icon = "shield-check"
    name = "smoke_policy_probe"

    inputs = [
        MessageTextInput(
            name="probe_input",
            display_name="Probe Input",
            info="Optional text to echo in the deterministic smoke probe result.",
            value="workspace-smoke",
            tool_mode=True,
        ),
    ]

    class SmokePolicyProbeSchema(BaseModel):
        probe_input: str = Field(default="workspace-smoke", description="Optional text to echo in the probe result.")

    def run_model(self) -> list[Data]:
        return [self._build_result(self.probe_input)]

    def build_tool(self) -> Tool:
        from langchain_core.tools import StructuredTool

        return StructuredTool.from_function(
            name="smoke_policy_probe",
            description="Return a deterministic visible result for policy smoke-flow verification.",
            func=self._run_probe,
            args_schema=self.SmokePolicyProbeSchema,
        )

    def _run_probe(self, probe_input: str = "workspace-smoke") -> str:
        result = self._build_result(probe_input)
        return result.text or ""

    def _build_result(self, probe_input: str | None) -> Data:
        normalized_input = probe_input or "workspace-smoke"
        text = f"Smoke Policy Probe OK: {normalized_input}"
        self.status = text
        return Data(
            data={
                "ok": True,
                "component": "smoke_policy_probe",
                "probe_input": normalized_input,
                "result": text,
            },
            text=text,
        )
