"""Controlled PowerPoint processing engine for Microsoft connector adapters."""

from lfx.components.microsoft.connector_service.powerpoint.converter import PowerPointConverter
from lfx.components.microsoft.connector_service.powerpoint.engine import (
    add_slide,
    create_from_template,
    extract_text,
    update_slide,
    validate_no_unsafe_refs,
    validate_placeholders,
    validate_presentation_extension,
)
from lfx.components.microsoft.connector_service.powerpoint.models import (
    PowerPointAddSlideRequest,
    PowerPointTemplateRequest,
    PowerPointUpdateSlideRequest,
)

__all__ = [
    "PowerPointAddSlideRequest",
    "PowerPointConverter",
    "PowerPointTemplateRequest",
    "PowerPointUpdateSlideRequest",
    "add_slide",
    "create_from_template",
    "extract_text",
    "update_slide",
    "validate_no_unsafe_refs",
    "validate_placeholders",
    "validate_presentation_extension",
]
