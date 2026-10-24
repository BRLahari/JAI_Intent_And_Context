"""Deterministic presentation of SQL evidence; no model, network or database calls."""

import json
import math
import re
from decimal import Decimal, InvalidOperation

from lfx.custom.custom_component.component import Component
from lfx.io import MessageTextInput, Output
from lfx.schema.message import Message

MAX_TEXT = 500_000
MAX_COLUMNS = 20
MIN_ROWS = 2
MAX_ROWS = 200
MAX_COLUMN_NAME = 80
MAX_CELL_TEXT = 500


class JAIVisualizationFormatter(Component):
    display_name = "JAI Visualization Formatter"
    description = "Build charts and summary cards from successful SQL evidence without additional calls."
    icon = "ChartNoAxesCombined"
    name = "JAIVisualizationFormatter"
    inputs = [
        MessageTextInput(name="answer", display_name="Final Answer", required=True),
        MessageTextInput(name="evidence", display_name="SQL Evidence", required=True),
        MessageTextInput(name="question", display_name="Business Question", required=True),
    ]
    outputs = [Output(display_name="Visual Answer", name="visual_answer", method="format_answer")]

    @staticmethod
    def _text(value):
        return str(getattr(value, "text", value) or "")

    @staticmethod
    def _number(value):
        if isinstance(value, bool) or value is None:
            return None
        if not isinstance(value, (int, float, str)):
            return None
        try:
            result = Decimal(str(value))
            return result if result.is_finite() and abs(result) <= Decimal("1e15") else None
        except InvalidOperation:
            return None

    @staticmethod
    def _payloads(text):
        if len(text) > MAX_TEXT:
            return []
        decoder = json.JSONDecoder()
        found = []
        offset = 0
        for _ in range(500):
            start = text.find("{", offset)
            if start < 0:
                break
            try:
                value, length = decoder.raw_decode(text[start:])
                offset = start + length
                if isinstance(value, dict) and value.get("status") == "SUCCESS" and value.get("executed_query"):
                    found.append(value)
            except ValueError:
                offset = start + 1
        return found

    @classmethod
    def _presentation(cls, evidence, question):
        candidates = cls._payloads(evidence)
        datasets, charts, kpis = [], [], []
        for payload in candidates:
            columns, rows = payload.get("columns"), payload.get("rows")
            if (
                not isinstance(columns, list)
                or not 1 <= len(columns) <= MAX_COLUMNS
                or not isinstance(rows, list)
                or not MIN_ROWS <= len(rows) <= MAX_ROWS
            ):
                continue
            if any(
                not isinstance(c, str)
                or not c
                or len(c) > MAX_COLUMN_NAME
                or c in {"__proto__", "constructor", "prototype"}
                for c in columns
            ) or len(set(columns)) != len(columns):
                continue
            if any(not isinstance(row, dict) or set(row) != set(columns) for row in rows):
                continue
            if any(
                value is not None
                and not (isinstance(value, str) and len(value) <= MAX_CELL_TEXT)
                and not (type(value) in (int, float) and math.isfinite(value))
                for row in rows
                for value in row.values()
            ):
                continue
            numeric = [
                c
                for c in columns
                if all(row[c] is None or cls._number(row[c]) is not None for row in rows)
                and any(row[c] is not None for row in rows)
            ]
            categories = [c for c in columns if c not in numeric and all(row[c] is not None for row in rows)]
            if not numeric or not categories:
                continue
            category = next((c for c in categories if "date" in c.lower()), categories[0])
            metrics = [c for c in numeric if "total" not in c.lower() and not c.lower().endswith("_id")][:1]
            if not metrics:
                continue
            dataset_id = "sql_results"
            title = question.strip()[:180] or "SQL result data"
            partial = payload.get("truncated") is not False
            datasets.append({"id": dataset_id, "title": title, "columns": columns, "rows": rows, "truncated": partial})
            chart_type = (
                "line" if "date" in category.lower() or re.search(r"\bline\b", question, re.IGNORECASE) else "bar"
            )
            charts.append(
                {
                    "type": chart_type,
                    "title": f"{metrics[0].replace('_', ' ')} by {category.replace('_', ' ')}"[:180],
                    "dataset": dataset_id,
                    "x": category,
                    "series": [{"key": c, "label": c.replace("_", " ")[:80]} for c in metrics],
                }
            )
            # KPI totals must come from a SQL total field, never a daily/category row.
            totals = [
                c
                for c in numeric
                if "total" in c.lower() and rows[0][c] is not None and all(row[c] == rows[0][c] for row in rows)
            ]
            if totals and not partial:
                column = totals[0]
                datasets.append(
                    {
                        "id": "summary",
                        "title": "SQL summary",
                        "columns": [column],
                        "rows": [{column: rows[0][column]}],
                        "truncated": False,
                    }
                )
                kpis.append(
                    {
                        "label": column.replace("_", " ")[:180],
                        "dataset": "summary",
                        "row": 0,
                        "column": column,
                        "tone": "neutral",
                    }
                )
            break
        if not charts:
            return None
        return {
            "type": "data_visualization",
            "version": 1,
            "datasets": datasets,
            "charts": charts,
            "kpis": kpis,
            "insights": [],
        }

    def format_answer(self) -> Message:
        answer = self._text(self.answer)
        presentation = self._presentation(self._text(self.evidence), self._text(self.question))
        if presentation is None:
            self.status = "No compatible successful SQL rows; answer preserved."
            return Message(text=answer)
        # Replace a model-produced visualization with data references built here.
        prose = re.sub(r"```jai-visualization[^\S\n]*\r?\n[\s\S]*?\r?\n```", "", answer).strip()
        self.status = f"Rendered {len(presentation['datasets'][0]['rows'])} SQL rows; no additional calls."
        return Message(
            text=prose
            + "\n\n```jai-visualization\n"
            + json.dumps(presentation, ensure_ascii=False, allow_nan=False)
            + "\n```"
        )
