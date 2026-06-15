from __future__ import annotations

from io import BytesIO

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft.connector_service.powerpoint import (
    add_slide,
    create_from_template,
    extract_text,
    update_slide,
    validate_no_unsafe_refs,
    validate_placeholders,
    validate_presentation_extension,
)
from lfx.components.microsoft.connector_service.powerpoint.converter import PowerPointConverter
from lfx.components.microsoft.connector_service.powerpoint.models import (
    PowerPointAddSlideRequest,
    PowerPointTemplateRequest,
    PowerPointUpdateSlideRequest,
    SlideSelector,
)
from PIL import Image
from pptx import Presentation
from pptx.util import Inches


class StubConverter(PowerPointConverter):
    def __init__(self, output: bytes | None = None) -> None:
        self.output = output
        self.called = False

    def convert_ppt_to_pptx(self, input_bytes: bytes) -> bytes:
        assert input_bytes == b"legacy-ppt"
        self.called = True
        if self.output is None:
            msg = "converter unavailable"
            raise MicrosoftConnectorError(code="OPERATION_NOT_ALLOWED", message=msg, details={"converter": "stub"})
        return self.output


def make_pptx(*, with_placeholders: bool = False, split_run_placeholder: bool = False) -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    title = "{{title}}" if with_placeholders else "Quarterly Review"
    textbox = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(5), Inches(0.6))
    textbox.text_frame.text = title
    body = slide.shapes.add_textbox(Inches(0.5), Inches(1.3), Inches(5), Inches(0.6))
    if split_run_placeholder:
        paragraph = body.text_frame.paragraphs[0]
        paragraph.add_run().text = "{{bo"
        paragraph.add_run().text = "dy}}"
    else:
        body.text_frame.text = "{{body}}" if with_placeholders else "Revenue and roadmap"
    image = slide.shapes.add_textbox(Inches(0.5), Inches(2.1), Inches(2), Inches(1))
    image.text_frame.text = "{{hero_image}}" if with_placeholders else "Image"
    table = slide.shapes.add_textbox(Inches(0.5), Inches(3.4), Inches(5), Inches(1.2))
    table.text_frame.text = "{{summary_table}}" if with_placeholders else "Table"
    buffer = BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def slide_count(pptx_bytes: bytes) -> int:
    return len(Presentation(BytesIO(pptx_bytes)).slides)


def slide_texts(pptx_bytes: bytes) -> list[str]:
    return [
        "\n".join(shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False))
        for slide in Presentation(BytesIO(pptx_bytes)).slides
    ]


def image_bytes() -> bytes:
    image = Image.new("RGB", (16, 16), color=(200, 20, 20))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def presentation_text(pptx_bytes: bytes) -> str:
    result = extract_text(pptx_bytes, "deck.pptx")
    assert "index_id" not in result
    return result["text"]


def test_validate_presentation_extension_accepts_only_powerpoint_files() -> None:
    assert validate_presentation_extension("demo.pptx") == ".pptx"
    assert validate_presentation_extension("demo.ppt") == ".ppt"
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        validate_presentation_extension("demo.pdf")
    assert exc_info.value.code == "INVALID_INPUT"


def test_placeholder_regex_validation_rejects_invalid_names() -> None:
    validate_placeholders({"text": "{{valid_name_1}}"})
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        validate_placeholders({"text": "{{Invalid-Name}}"})
    assert exc_info.value.code == "INVALID_INPUT"
    assert exc_info.value.details["expected"] == "^[a-z0-9_]+$"


def test_rejects_arbitrary_urls_and_code_execution_fields() -> None:
    with pytest.raises(MicrosoftConnectorError):
        validate_no_unsafe_refs({"image": {"url": "https://example.invalid/image.png"}})
    with pytest.raises(MicrosoftConnectorError):
        validate_no_unsafe_refs({"command": "python -c pass"})
    with pytest.raises(MicrosoftConnectorError):
        validate_no_unsafe_refs({"callback": lambda: None})


def test_extract_text_from_synthetic_pptx_has_no_rag_fields() -> None:
    result = extract_text(make_pptx(), "deck.pptx")
    assert result == {
        "text": "Quarterly Review\nRevenue and roadmap\nImage\nTable",
        "slides": [{"slide_index": 0, "text": "Quarterly Review\nRevenue and roadmap\nImage\nTable"}],
    }
    assert "index_id" not in result


def test_create_from_template_returns_valid_pptx_and_defaults_to_create_new() -> None:
    request = PowerPointTemplateRequest(slides=[{"text": {"title": "Created", "body": ["One", "Two"]}}])
    assert request.output.mode == "create_new"
    output = create_from_template(make_pptx(with_placeholders=True), request)
    assert slide_count(output) == 1
    assert "Created" in presentation_text(output)
    assert "One" in presentation_text(output)


def test_create_from_template_with_zero_slides_returns_valid_empty_template_output() -> None:
    output = create_from_template(make_pptx(with_placeholders=True), PowerPointTemplateRequest(slides=[]))

    assert slide_count(output) == 0
    assert presentation_text(output) == ""


def test_create_from_template_with_three_slide_payloads_generates_independent_slides() -> None:
    output = create_from_template(
        make_pptx(with_placeholders=True),
        PowerPointTemplateRequest(
            slides=[
                {"text": {"title": "First", "body": "Alpha only"}},
                {"text": {"title": "Second", "body": "Beta only"}},
                {"text": {"title": "Third", "body": "Gamma only"}},
            ]
        ),
    )

    assert slide_count(output) == 3
    texts = slide_texts(output)
    assert "First" in texts[0]
    assert "Alpha only" in texts[0]
    assert "Beta only" not in texts[0]
    assert "Gamma only" not in texts[0]
    assert "Second" in texts[1]
    assert "Beta only" in texts[1]
    assert "Alpha only" not in texts[1]
    assert "Gamma only" not in texts[1]
    assert "Third" in texts[2]
    assert "Gamma only" in texts[2]
    assert "Alpha only" not in texts[2]
    assert "Beta only" not in texts[2]


def test_update_slide_replaces_text_placeholder_split_across_runs() -> None:
    output = update_slide(
        make_pptx(with_placeholders=True, split_run_placeholder=True),
        PowerPointUpdateSlideRequest(updates={"text": {"body": "Replaced split run"}}),
    )

    text = presentation_text(output)
    assert "Replaced split run" in text
    assert "{{body}}" not in text


def test_add_slide_increases_slide_count() -> None:
    source = make_pptx()
    output = add_slide(source, PowerPointAddSlideRequest(slide={"title": "Added slide", "bullets": ["A", "B"]}))
    assert slide_count(output) == slide_count(source) + 1
    assert "Added slide" in presentation_text(output)


def test_update_slide_replaces_text_and_bullet_markers() -> None:
    output = update_slide(
        make_pptx(with_placeholders=True),
        PowerPointUpdateSlideRequest(
            slide_selector=SlideSelector(slide_index=0),
            updates={"text": {"title": "Updated", "body": ["Alpha", "Beta"]}},
        ),
    )
    text = presentation_text(output)
    assert "Updated" in text
    assert "Alpha" in text
    assert "{{title}}" not in text


def test_update_slide_handles_image_placeholder_with_backend_fetched_bytes() -> None:
    output = update_slide(
        make_pptx(with_placeholders=True),
        PowerPointUpdateSlideRequest(
            updates={"images": {"hero_image": {"content": image_bytes()}}},
        ),
    )
    slide = Presentation(BytesIO(output)).slides[0]
    assert any(shape.shape_type == 13 for shape in slide.shapes)


def test_update_slide_rejects_unresolved_image_refs() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        update_slide(
            make_pptx(with_placeholders=True),
            PowerPointUpdateSlideRequest(updates={"images": {"hero_image": {"drive_item_id": "item-1"}}}),
        )
    assert exc_info.value.code == "INVALID_INPUT"


def test_update_slide_handles_table_placeholder() -> None:
    output = update_slide(
        make_pptx(with_placeholders=True),
        PowerPointUpdateSlideRequest(
            updates={"tables": {"summary_table": {"headers": ["Metric", "Value"], "rows": [["ARR", "$1"]]}}},
        ),
    )
    text = presentation_text(output)
    assert "Metric" in text
    assert "ARR" in text


def test_update_slide_invalid_table_payload_returns_invalid_input() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        update_slide(
            make_pptx(with_placeholders=True),
            PowerPointUpdateSlideRequest(updates={"tables": {"summary_table": {"headers": [], "rows": "not rows"}}}),
        )

    assert exc_info.value.code == "INVALID_INPUT"


def test_ppt_conversion_abstraction_is_called_for_legacy_ppt_editing() -> None:
    converter = StubConverter(make_pptx())
    output = add_slide(
        b"legacy-ppt",
        PowerPointAddSlideRequest(slide={"title": "Converted"}),
        file_name="legacy.ppt",
        converter=converter,
    )
    assert converter.called is True
    assert "Converted" in presentation_text(output)


def test_converter_unavailable_returns_structured_error() -> None:
    converter = StubConverter(None)
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        update_slide(
            b"legacy-ppt",
            PowerPointUpdateSlideRequest(updates={"text": {"title": "Nope"}}),
            file_name="legacy.ppt",
            converter=converter,
        )
    assert converter.called is True
    assert exc_info.value.code == "OPERATION_NOT_ALLOWED"


def test_create_from_template_generates_one_slide_per_payload_with_independent_values() -> None:
    source = make_pptx(with_placeholders=True)
    output = create_from_template(
        source,
        PowerPointTemplateRequest(
            slides=[
                {"text": {"title": "First", "body": "Alpha"}},
                {"text": {"title": "Second", "body": "Beta"}},
                {"text": {"title": "Third", "body": "Gamma"}},
            ]
        ),
    )

    presentation = Presentation(BytesIO(output))
    assert len(presentation.slides) == 3
    slide_texts = [
        "\n".join(text for shape in slide.shapes if getattr(shape, "has_text_frame", False) for text in [shape.text])
        for slide in presentation.slides
    ]
    assert slide_texts == [
        "First\nAlpha\n{{hero_image}}\n{{summary_table}}",
        "Second\nBeta\n{{hero_image}}\n{{summary_table}}",
        "Third\nGamma\n{{hero_image}}\n{{summary_table}}",
    ]
    assert "{{title}}" not in presentation_text(output)
    assert "{{body}}" not in presentation_text(output)
    assert slide_count(source) == 1


def test_create_from_template_rejects_invalid_placeholder_update_names() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        create_from_template(
            make_pptx(with_placeholders=True),
            PowerPointTemplateRequest(slides=[{"text": {"Invalid-Name": "Nope"}}]),
        )
    assert exc_info.value.code == "INVALID_INPUT"
