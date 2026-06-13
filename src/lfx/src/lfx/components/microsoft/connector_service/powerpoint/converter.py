"""Safe converter abstraction for legacy .ppt slide-level processing."""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass

from lfx.components.microsoft.connector_service.powerpoint.errors import converter_unavailable

CONVERTER_COMMAND_ENV = "LANGFLOW_MICROSOFT_POWERPOINT_CONVERTER_COMMAND"


class PowerPointConverter:
    """Converter protocol for legacy .ppt files."""

    def convert_ppt_to_pptx(self, input_bytes: bytes) -> bytes:
        raise NotImplementedError


@dataclass(frozen=True)
class EnvCommandPowerPointConverter(PowerPointConverter):
    """Run an operator-configured converter command with bytes over stdin/stdout."""

    command_env: str = CONVERTER_COMMAND_ENV

    def convert_ppt_to_pptx(self, input_bytes: bytes) -> bytes:
        command = os.getenv(self.command_env)
        if not command:
            message = "PowerPoint .ppt slide-level editing requires an approved .ppt to .pptx converter."
            raise converter_unavailable(message, converter_env=self.command_env)
        # The command is deployment-configured, split without shell expansion, and never comes from user payloads.
        completed = subprocess.run(  # noqa: S603
            shlex.split(command),
            input=input_bytes,
            capture_output=True,
            check=False,
            timeout=60,
        )
        if completed.returncode != 0 or not completed.stdout:
            message = "PowerPoint .ppt conversion failed."
            raise converter_unavailable(message, converter_env=self.command_env, returncode=completed.returncode)
        return completed.stdout


__all__ = ["CONVERTER_COMMAND_ENV", "EnvCommandPowerPointConverter", "PowerPointConverter"]
