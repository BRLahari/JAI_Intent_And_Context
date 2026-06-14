"""Deterministic server-side PowerPoint processing engine."""

from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from io import BytesIO
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Inches, Pt

from lfx.components.microsoft.connector_service.powerpoint.converter import (
    EnvCommandPowerPointConverter,
    PowerPointConverter,
)
from lfx.components.microsoft.connector_service.powerpoint.errors import invalid_input
from lfx.components.microsoft.connector_service.powerpoint.models import (
    PowerPointAddSlideRequest,
    PowerPointTemplateRequest,
    PowerPointUpdateSlideRequest,
)
from lfx.components.microsoft.connector_service.powerpoint.placeholders import (
    PLACEHOLDER_PATTERN,
    extract_placeholder_names,
    validate_no_unsafe_refs,
    validate_placeholder_name,
    validate_placeholders,
)

SUPPORTED_EXTENSIONS = (".pptx", ".ppt")
EDITABLE_EXTENSION = ".pptx"
LEGACY_EXTENSION = ".ppt"


def validate_presentation_extension(file_name: str) -> str:
    extension = _extension(file_name)
    if extension not in SUPPORTED_EXTENSIONS:
        message = "PowerPoint presentations must use a supported extension."
        raise invalid_input(message, file_name=file_name, supported_extensions=list(SUPPORTED_EXTENSIONS))
    return extension


def extract_text(
    presentation_bytes: bytes,
    file_name: str,
    *,
    converter: PowerPointConverter | None = None,
) -> dict[str, Any]:
    presentation = _load_presentation(presentation_bytes, file_name, converter=converter)
    slides = []
    all_text: list[str] = []
    for index, slide in enumerate(presentation.slides):
        fragments = [text for shape in slide.shapes for text in _shape_text_fragments(shape)]
        slide_text = "\n".join(fragment for fragment in fragments if fragment)
        if slide_text:
            all_text.append(slide_text)
        slides.append({"slide_index": index, "text": slide_text})
    return {"text": "\n\n".join(all_text), "slides": slides}


def create_from_template(
    template_bytes: bytes,
    request_model: PowerPointTemplateRequest | Mapping[str, Any],
    *,
    file_name: str = "template.pptx",
    converter: PowerPointConverter | None = None,
) -> bytes:
    request = _coerce_template_request(request_model)
    _validate_request_payload(request.model_dump())
    presentation = _load_presentation(template_bytes, file_name, converter=converter)
    if not presentation.slides:
        message = "PowerPoint template presentations must contain at least one slide."
        raise invalid_input(message)

    template_slide = presentation.slides[0]
    for slide_payload in request.slides:
        slide = _add_slide_from_template_basis(presentation, template_slide)
        _apply_updates_to_slide(slide, _flatten_slide_payload(slide_payload))
    _remove_slide(presentation, 0)
    return _save_presentation(presentation)


def add_slide(
    presentation_bytes: bytes,
    request_model: PowerPointAddSlideRequest | Mapping[str, Any],
    *,
    file_name: str = "presentation.pptx",
    converter: PowerPointConverter | None = None,
) -> bytes:
    request = _coerce_add_slide_request(request_model)
    _validate_request_payload(request.model_dump())
    presentation = _load_presentation(presentation_bytes, file_name, converter=converter)
    layout = presentation.slide_layouts[6]
    slide = presentation.slides.add_slide(layout)
    _populate_new_slide(slide, request.slide)
    return _save_presentation(presentation)


def update_slide(
    presentation_bytes: bytes,
    request_model: PowerPointUpdateSlideRequest | Mapping[str, Any],
    *,
    file_name: str = "presentation.pptx",
    converter: PowerPointConverter | None = None,
) -> bytes:
    request = _coerce_update_slide_request(request_model)
    _validate_request_payload(request.model_dump(exclude={"image_bytes"}))
    presentation = _load_presentation(presentation_bytes, file_name, converter=converter)
    slide_index = request.slide_selector.slide_index
    if slide_index >= len(presentation.slides):
        message = "PowerPoint slide selector is out of range."
        raise invalid_input(message, slide_index=slide_index, slide_count=len(presentation.slides))
    updates = dict(request.updates)
    if request.image_bytes:
        updates["images"] = {name: {"content": content} for name, content in request.image_bytes.items()}
    _apply_updates_to_slide(presentation.slides[slide_index], updates)
    return _save_presentation(presentation)


def _load_presentation(
    presentation_bytes: bytes,
    file_name: str,
    *,
    converter: PowerPointConverter | None,
):
    extension = validate_presentation_extension(file_name)
    content = presentation_bytes
    if extension == LEGACY_EXTENSION:
        converter = converter or EnvCommandPowerPointConverter()
        # Legacy .ppt slide editing/extraction is only allowed after approved conversion to .pptx.
        content = converter.convert_ppt_to_pptx(presentation_bytes)
    try:
        return Presentation(BytesIO(content))
    except Exception as exc:
        message = "PowerPoint presentation content is not a valid .pptx package."
        raise invalid_input(message, file_name=file_name) from exc


def _validate_request_payload(payload: Mapping[str, Any]) -> None:
    validate_no_unsafe_refs(payload)
    validate_placeholders(payload)
    _validate_update_placeholder_keys(payload)


def _add_slide_from_template_basis(presentation: Any, template_slide: Any) -> Any:
    try:
        slide = presentation.slides.add_slide(template_slide.slide_layout)
    except (IndexError, KeyError, AttributeError, ValueError):
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])

    # python-pptx does not expose a public full-slide clone API. Copying raw shape
    # XML is safe for the text/table placeholder shapes this engine owns, but it
    # does not recreate arbitrary source relationships such as embedded media,
    # charts, or slide-level theme overrides. Those template/theme details remain
    # constrained by the selected slide layout until python-pptx supports cloning.
    _copy_safe_template_shapes(template_slide, slide)
    return slide


def _copy_safe_template_shapes(source_slide: Any, target_slide: Any) -> None:
    for shape in source_slide.shapes:
        if _shape_has_external_relationships(shape):
            continue
        target_slide.shapes._spTree.insert_element_before(deepcopy(shape.element), "p:extLst")  # noqa: SLF001


def _shape_has_external_relationships(shape: Any) -> bool:
    return shape.shape_type in {MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.CHART, MSO_SHAPE_TYPE.MEDIA}


def _validate_update_placeholder_keys(payload: Any) -> None:
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            if str(key) in {"text", "images", "tables"} and isinstance(value, Mapping):
                for placeholder in value:
                    validate_placeholder_name(str(placeholder))
            else:
                _validate_update_placeholder_keys(value)
    elif isinstance(payload, list | tuple):
        for item in payload:
            _validate_update_placeholder_keys(item)


def _apply_updates_to_slide(slide: Any, updates: Mapping[str, Any]) -> None:
    text_updates = _text_updates(updates)
    for shape in list(slide.shapes):
        if not getattr(shape, "has_text_frame", False):
            continue
        placeholders = extract_placeholder_names(shape.text)
        if not placeholders:
            continue
        for placeholder in placeholders:
            validate_placeholder_name(placeholder)
            if placeholder in text_updates:
                _replace_text_placeholder(shape, placeholder, text_updates[placeholder])
            if placeholder in _image_updates(updates):
                _replace_shape_with_image(slide, shape, _image_updates(updates)[placeholder])
                break
            if placeholder in _table_updates(updates):
                _replace_shape_with_table(slide, shape, _table_updates(updates)[placeholder])
                break


def _replace_text_placeholder(shape: Any, placeholder: str, value: Any) -> None:
    marker_pattern = re_marker(placeholder)
    if isinstance(value, list):
        shape.text = "\n".join(str(item) for item in value)
        return
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            run.text = marker_pattern.sub(str(value), run.text)
    if marker_pattern.search(shape.text):
        shape.text = marker_pattern.sub(str(value), shape.text)


def _replace_shape_with_image(slide: Any, shape: Any, image_update: Any) -> None:
    image_bytes = _image_content(image_update)
    left, top, width, height = shape.left, shape.top, shape.width, shape.height
    _remove_shape(shape)
    slide.shapes.add_picture(BytesIO(image_bytes), left, top, width=width, height=height)


def _replace_shape_with_table(slide: Any, shape: Any, table_update: Any) -> None:
    if not isinstance(table_update, Mapping):
        message = "PowerPoint table placeholder updates must be objects."
        raise invalid_input(message)
    headers = table_update.get("headers")
    rows = table_update.get("rows")
    if not isinstance(headers, list) or not headers or not isinstance(rows, list):
        message = "PowerPoint table updates require headers and rows."
        raise invalid_input(message)
    left, top, width, height = shape.left, shape.top, shape.width, shape.height
    _remove_shape(shape)
    table_shape = slide.shapes.add_table(len(rows) + 1, len(headers), left, top, width, height)
    table = table_shape.table
    for col_index, header in enumerate(headers):
        table.cell(0, col_index).text = str(header)
    for row_index, row in enumerate(rows, start=1):
        if not isinstance(row, list):
            message = "PowerPoint table rows must be lists."
            raise invalid_input(message, row_index=row_index - 1)
        for col_index, value in enumerate(row[: len(headers)]):
            table.cell(row_index, col_index).text = str(value)


def _populate_new_slide(slide: Any, payload: Mapping[str, Any]) -> None:
    title = payload.get("title") or payload.get("text") or ""
    body = payload.get("body") or payload.get("bullets") or ""
    if title:
        box = slide.shapes.add_textbox(Inches(0.6), Inches(0.5), Inches(8.0), Inches(0.8))
        box.text_frame.text = str(title)
        box.text_frame.paragraphs[0].font.size = Pt(28)
    if body:
        body_box = slide.shapes.add_textbox(Inches(0.8), Inches(1.5), Inches(8.0), Inches(4.8))
        body_box.text_frame.text = "\n".join(str(item) for item in body) if isinstance(body, list) else str(body)


def _flatten_slide_payload(slide_payload: Mapping[str, Any]) -> dict[str, Any]:
    updates = dict(slide_payload.get("updates", {})) if isinstance(slide_payload.get("updates"), Mapping) else {}
    for key in ("text", "images", "tables"):
        if key in slide_payload and key not in updates:
            updates[key] = slide_payload[key]
    return updates


def _text_updates(updates: Mapping[str, Any]) -> dict[str, Any]:
    raw = updates.get("text", updates)
    if not isinstance(raw, Mapping):
        return {}
    return {str(key): value for key, value in raw.items() if key not in {"images", "tables"}}


def _image_updates(updates: Mapping[str, Any]) -> dict[str, Any]:
    raw = updates.get("images", {})
    return {str(key): value for key, value in raw.items()} if isinstance(raw, Mapping) else {}


def _table_updates(updates: Mapping[str, Any]) -> dict[str, Any]:
    raw = updates.get("tables", {})
    return {str(key): value for key, value in raw.items()} if isinstance(raw, Mapping) else {}


def _image_content(image_update: Any) -> bytes:
    if isinstance(image_update, bytes):
        return image_update
    if isinstance(image_update, Mapping):
        content = image_update.get("content") or image_update.get("image_bytes")
        if isinstance(content, bytes):
            return content
        if image_update.get("drive_item_id") or image_update.get("content_ref"):
            message = "PowerPoint image refs must be resolved to image bytes before engine execution."
            raise invalid_input(message)
    message = "PowerPoint image placeholder updates require backend-fetched image bytes."
    raise invalid_input(message)


def _remove_slide(presentation: Any, slide_index: int) -> None:
    slides = presentation.slides
    slide_id = slides._sldIdLst[slide_index]  # noqa: SLF001
    relationship_id = slide_id.rId
    slides._sldIdLst.remove(slide_id)  # noqa: SLF001
    presentation.part.drop_rel(relationship_id)


def _remove_shape(shape: Any) -> None:
    element = shape._element  # noqa: SLF001
    element.getparent().remove(element)


def _shape_text_fragments(shape: Any) -> list[str]:
    fragments: list[str] = []
    if getattr(shape, "has_text_frame", False):
        fragments.append(shape.text)
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            fragments.extend(cell.text for cell in row.cells if cell.text)
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for nested in shape.shapes:
            fragments.extend(_shape_text_fragments(nested))
    return fragments


def _save_presentation(presentation: Any) -> bytes:
    buffer = BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def _coerce_template_request(value: PowerPointTemplateRequest | Mapping[str, Any]) -> PowerPointTemplateRequest:
    return value if isinstance(value, PowerPointTemplateRequest) else PowerPointTemplateRequest.model_validate(value)


def _coerce_add_slide_request(value: PowerPointAddSlideRequest | Mapping[str, Any]) -> PowerPointAddSlideRequest:
    return value if isinstance(value, PowerPointAddSlideRequest) else PowerPointAddSlideRequest.model_validate(value)


def _coerce_update_slide_request(
    value: PowerPointUpdateSlideRequest | Mapping[str, Any],
) -> PowerPointUpdateSlideRequest:
    if isinstance(value, PowerPointUpdateSlideRequest):
        return value
    return PowerPointUpdateSlideRequest.model_validate(value)


def _extension(file_name: str) -> str:
    normalized = file_name.lower().strip()
    for extension in SUPPORTED_EXTENSIONS:
        if normalized.endswith(extension):
            return extension
    return ""


def re_marker(placeholder: str):
    return PLACEHOLDER_PATTERN if placeholder == "" else re.compile(r"{{\s*" + re.escape(placeholder) + r"\s*}}")


__all__ = [
    "SUPPORTED_EXTENSIONS",
    "add_slide",
    "create_from_template",
    "extract_text",
    "update_slide",
    "validate_no_unsafe_refs",
    "validate_placeholders",
    "validate_presentation_extension",
]
