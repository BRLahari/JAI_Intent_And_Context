from __future__ import annotations

import base64
from copy import deepcopy
from io import BytesIO

import pytest
from lfx.components.microsoft._shared.errors import INVALID_INPUT, MicrosoftConnectorError
from lfx.components.microsoft.connector_service.powerpoint.engine import (
    create_from_template,
    extract_text,
    update_slide,
)
from pptx import Presentation
from pptx.util import Inches

_ONE_PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMB/axn2nQAAAAASUVORK5CYII="
)


def _template_bytes() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    placeholders = [
        ("title", "{{title}}", 0.5, 0.4, 8.5, 0.5),
        ("repeat_a", "First {{repeat}}", 0.5, 1.0, 4.0, 0.5),
        ("repeat_b", "Second {{repeat}}", 5.0, 1.0, 4.0, 0.5),
        ("image", "{{hero_image}}", 0.5, 1.8, 2.0, 1.0),
        ("table", "{{metrics_table}}", 3.0, 1.8, 5.0, 1.5),
    ]
    for _name, text, left, top, width, height in placeholders:
        box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
        box.text_frame.text = text
    buffer = BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def _template_with_split_run_placeholder_bytes() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(5), Inches(0.6))
    paragraph = box.text_frame.paragraphs[0]
    paragraph.add_run().text = "{{ti"
    paragraph.add_run().text = "tle}}"
    buffer = BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def _presentation_from_bytes(content: bytes) -> Presentation:
    return Presentation(BytesIO(content))


def _slide_text(slide) -> str:
    fragments: list[str] = []
    for shape in slide.shapes:
        if getattr(shape, "has_text_frame", False):
            fragments.append(shape.text)
        if getattr(shape, "has_table", False):
            for row in shape.table.rows:
                fragments.extend(cell.text for cell in row.cells)
    return "\n".join(fragments)


def test_create_from_template_with_zero_slides_returns_valid_empty_template_output() -> None:
    generated = create_from_template(_template_bytes(), {"slides": []})

    presentation = _presentation_from_bytes(generated)
    assert len(presentation.slides) == 0
    assert extract_text(generated, "generated.pptx") == {"text": "", "slides": []}


def test_create_from_template_generates_one_slide_per_payload_with_corresponding_content() -> None:
    generated = create_from_template(
        _template_bytes(),
        {
            "slides": [
                {"text": {"title": "Slide Alpha", "repeat": "Alpha Repeat"}},
                {"text": {"title": "Slide Beta", "repeat": "Beta Repeat"}},
                {"text": {"title": "Slide Gamma", "repeat": "Gamma Repeat"}},
            ]
        },
    )

    presentation = _presentation_from_bytes(generated)

    assert len(presentation.slides) == 3
    for index, expected in enumerate(["Alpha", "Beta", "Gamma"]):
        text = _slide_text(presentation.slides[index])
        assert f"Slide {expected}" in text
        assert f"{expected} Repeat" in text


def test_create_from_template_with_three_slide_payloads_generates_independent_placeholder_values() -> None:
    generated = create_from_template(
        _template_bytes(),
        {
            "slides": [
                {"text": {"title": "First", "repeat": "Alpha only"}},
                {"text": {"title": "Second", "repeat": "Beta only"}},
                {"text": {"title": "Third", "repeat": "Gamma only"}},
            ]
        },
    )

    presentation = _presentation_from_bytes(generated)
    assert len(presentation.slides) == 3
    first, second, third = (_slide_text(slide) for slide in presentation.slides)
    assert "First" in first
    assert "Alpha only" in first
    assert "Beta only" not in first
    assert "Gamma only" not in first
    assert "Second" in second
    assert "Beta only" in second
    assert "Alpha only" not in second
    assert "Gamma only" not in second
    assert "Third" in third
    assert "Gamma only" in third
    assert "Alpha only" not in third
    assert "Beta only" not in third


def test_create_from_template_replaces_text_placeholder_split_across_runs() -> None:
    generated = create_from_template(
        _template_with_split_run_placeholder_bytes(),
        {"slides": [{"text": {"title": "Split run replacement"}}]},
    )

    text = extract_text(generated, "generated.pptx")["text"]
    assert "Split run replacement" in text
    assert "{{title}}" not in text


def test_create_from_template_repeated_placeholder_names_are_independent_per_generated_slide() -> None:
    generated = create_from_template(
        _template_bytes(),
        {
            "slides": [
                {"text": {"title": "One", "repeat": "First deck value"}},
                {"text": {"title": "Two", "repeat": "Second deck value"}},
            ]
        },
    )
    presentation = _presentation_from_bytes(generated)

    first_generated = _slide_text(presentation.slides[0])
    second_generated = _slide_text(presentation.slides[1])

    assert first_generated.count("First deck value") == 2
    assert second_generated.count("Second deck value") == 2
    assert "Second deck value" not in first_generated
    assert "First deck value" not in second_generated


def test_create_from_template_does_not_mutate_template_source_bytes() -> None:
    template = _template_bytes()
    original = deepcopy(template)

    generated = create_from_template(template, {"slides": [{"text": {"title": "Generated"}}]})

    assert template == original
    assert generated != template
    assert "Generated" not in extract_text(template, "template.pptx")["text"]


def test_create_from_template_invalid_placeholder_names_raise_standard_invalid_input() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        create_from_template(_template_bytes(), {"slides": [{"text": {"Bad-Name": "invalid"}}]})

    assert exc_info.value.code == INVALID_INPUT


def test_create_from_template_supports_text_image_and_table_updates() -> None:
    generated = create_from_template(
        _template_bytes(),
        {
            "slides": [
                {
                    "text": {"title": "Dashboard", "repeat": "Repeated"},
                    "images": {"hero_image": {"content": _ONE_PIXEL_PNG}},
                    "tables": {
                        "metrics_table": {
                            "headers": ["Metric", "Value"],
                            "rows": [["Revenue", "$10"], ["Users", "42"]],
                        }
                    },
                }
            ]
        },
    )
    slide = _presentation_from_bytes(generated).slides[0]
    text = _slide_text(slide)

    assert "Dashboard" in text
    assert "Repeated" in text
    assert "Revenue" in text
    assert "$10" in text
    assert any(shape.shape_type == 13 for shape in slide.shapes)
    assert any(getattr(shape, "has_table", False) for shape in slide.shapes)


def test_create_from_template_invalid_table_payload_returns_invalid_input() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        create_from_template(
            _template_bytes(),
            {"slides": [{"tables": {"metrics_table": {"headers": [], "rows": "not rows"}}}]},
        )

    assert exc_info.value.code == INVALID_INPUT


def test_extract_text_has_no_rag_side_effect_fields() -> None:
    result = extract_text(_template_bytes(), "template.pptx")

    assert {"text", "slides"} <= set(result)
    assert "index_id" not in repr(result)
    assert "rag" not in repr(result).lower()


def test_update_slide_image_replacement_works_with_backend_fetched_bytes() -> None:
    updated = update_slide(
        _template_bytes(),
        {
            "slide_selector": {"slide_index": 0},
            "updates": {"images": {"hero_image": {"content": _ONE_PIXEL_PNG}}},
        },
    )

    slide = _presentation_from_bytes(updated).slides[0]
    assert any(shape.shape_type == 13 for shape in slide.shapes)
    assert "{{hero_image}}" not in _slide_text(slide)


def test_update_slide_engine_never_fetches_urls() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        update_slide(
            _template_bytes(),
            {
                "slide_selector": {"slide_index": 0},
                "updates": {"images": {"hero_image": {"url": "https://evil.example/image.png"}}},
            },
        )

    assert exc_info.value.code == INVALID_INPUT
