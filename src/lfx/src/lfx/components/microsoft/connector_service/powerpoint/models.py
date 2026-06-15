"""Validated request models for controlled PowerPoint processing."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

OutputMode = Literal["create_new"]


class PowerPointOutputOptions(BaseModel):
    """Output policy; first release always creates a new file by default."""

    model_config = ConfigDict(extra="forbid")

    mode: OutputMode = "create_new"
    file_name: str | None = None


class SlideSelector(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slide_index: int = Field(default=0, ge=0)


class PowerPointTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    template: dict[str, Any] = Field(default_factory=dict)
    output: PowerPointOutputOptions = Field(default_factory=PowerPointOutputOptions)
    slides: list[dict[str, Any]] = Field(default_factory=list)


class PowerPointAddSlideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    output: PowerPointOutputOptions = Field(default_factory=PowerPointOutputOptions)
    slide: dict[str, Any] = Field(default_factory=dict)


class PowerPointUpdateSlideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    output: PowerPointOutputOptions = Field(default_factory=PowerPointOutputOptions)
    slide_selector: SlideSelector = Field(default_factory=SlideSelector)
    updates: dict[str, Any] = Field(default_factory=dict)
    image_bytes: dict[str, bytes] = Field(default_factory=dict)


__all__ = [
    "PowerPointAddSlideRequest",
    "PowerPointOutputOptions",
    "PowerPointTemplateRequest",
    "PowerPointUpdateSlideRequest",
    "SlideSelector",
]
