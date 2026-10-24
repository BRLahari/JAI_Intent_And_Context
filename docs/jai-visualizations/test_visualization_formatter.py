import importlib.util, json, sys
from pathlib import Path
from lfx.schema.message import Message

spec = importlib.util.spec_from_file_location(
    "jai_formatter", str(Path(__file__).parent / "components" / "visualization_formatter.py")
)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
Formatter = module.JAIVisualizationFormatter


def evidence(**overrides):
    value = {
        "status": "SUCCESS",
        "executed_query": "SELECT business_date, completed_orders, total_orders FROM results",
        "columns": ["business_date", "completed_orders", "total_orders"],
        "rows": [
            {"business_date": "2026-10-05", "completed_orders": 6, "total_orders": "40"},
            {"business_date": "2026-10-06", "completed_orders": 5, "total_orders": "40"},
        ],
        "truncated": False,
    }
    value.update(overrides)
    return json.dumps(value)


def test_exact_rows_and_summary_are_referenced():
    data = Formatter._presentation(evidence(), "Show daily orders line chart")
    assert data["datasets"][0]["rows"][0]["completed_orders"] == 6
    assert data["datasets"][1]["rows"] == [{"total_orders": "40"}]
    assert data["charts"][0]["type"] == "line"
    assert data["kpis"][0]["dataset"] == "summary"


def test_failed_empty_and_invalid_evidence_do_not_invent_chart():
    assert Formatter._presentation(evidence(status="ERROR"), "chart") is None
    assert Formatter._presentation(evidence(rows=[]), "chart") is None
    assert Formatter._presentation("Unverified claim: 40 orders", "chart") is None


def test_partial_sources_keep_warning_and_do_not_make_total_card():
    data = Formatter._presentation(evidence(truncated=True), "chart")
    assert data["datasets"][0]["truncated"] is True
    assert data["kpis"] == []


def test_component_replaces_model_chart_preserving_prose():
    c = Formatter()
    c.set(
        answer=Message(text="Supported answer\n```jai-visualization\n{}\n```"),
        evidence=Message(text=evidence()),
        question=Message(text="Daily orders"),
    )
    result = c.format_answer().text
    assert result.startswith("Supported answer")
    assert result.count("```jai-visualization") == 1
    assert '"summary"' in result


def test_bar_and_null_values():
    value = json.loads(evidence())
    value["columns"] = ["showroom", "orders"]
    value["rows"] = [{"showroom": "A", "orders": "12.50"}, {"showroom": "B", "orders": None}]
    data = Formatter._presentation(json.dumps(value), "Compare showrooms with a bar chart")
    assert data["charts"][0]["type"] == "bar"
    assert data["datasets"][0]["rows"][0]["orders"] == "12.50"
    assert data["datasets"][0]["rows"][1]["orders"] is None
