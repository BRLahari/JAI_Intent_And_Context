"""Deterministic SQL presentation; no extra model or business database queries."""

import json
import math
import re
from decimal import Decimal, InvalidOperation

from lfx.custom.custom_component.component import Component
from lfx.io import MessageInput, MessageTextInput, Output
from lfx.observability.workspace import get_workspace_observation_context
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
        MessageInput(name="answer", display_name="Final Answer", required=True),
        MessageInput(name="evidence", display_name="SQL Evidence", required=True),
        MessageInput(name="investigation_evidence", display_name="Investigation Evidence", required=False),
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
    def _evidence_payloads(cls, evidence):
        # MessageInput preserves the actual SQL tool output instead of only the
        # agent's paraphrase (which may change row encodings or omit fields).
        payloads = []
        seen_tool = False
        for raw_block in getattr(evidence, "content_blocks", []) or []:
            block = raw_block.model_dump() if hasattr(raw_block, "model_dump") else raw_block
            if not isinstance(block, dict):
                continue
            for raw_item in block.get("contents", []):
                item = raw_item.model_dump() if hasattr(raw_item, "model_dump") else raw_item
                if (
                    not isinstance(item, dict)
                    or item.get("type") != "tool_use"
                    or item.get("name") not in {"run_sql_query", "JAI-SQL-Investigation-Subflow_tool"}
                ):
                    continue
                seen_tool = True
                if item.get("error"):
                    continue
                output = item.get("output")
                if hasattr(output, "model_dump"):
                    output = output.model_dump()
                if isinstance(output, dict):
                    output = output.get("content", "")
                if isinstance(output, str):
                    payloads.extend(cls._payloads(output))
        return payloads if seen_tool else cls._payloads(cls._text(evidence))

    @classmethod
    def _comparison_rows(cls, columns, rows):
        if len(rows) != 1:
            return columns, rows, None
        pattern = r"last_week|previous_week|prev_week|current_period|previous_period"
        groups = {}
        for column in columns:
            match = re.search(pattern, column)
            if match and cls._number(rows[0][column]) is not None:
                signature = re.sub(pattern, "period", column)
                groups.setdefault(signature, []).append(column)
        for pair in groups.values():
            if len(pair) != 2:
                continue
            metric = re.sub(pattern, "", pair[0]).strip("_") or "value"
            return (
                ["period", metric],
                [{"period": c.replace("_", " "), metric: rows[0][c]} for c in pair],
                {"columns": columns, "rows": rows},
            )
        return columns, rows, None

    @staticmethod
    def _stamp_message(message):
        context = get_workspace_observation_context()
        if context is not None and context.run_id:
            metadata = dict(message.session_metadata or {})
            metadata["workspace_run_id"] = context.run_id
            if context.message_id:
                metadata["parent_message_id"] = context.message_id
                metadata["workspace_turn_id"] = context.message_id
            if context.user_id:
                metadata["user_id"] = context.user_id
            message.session_metadata = metadata
        return message

    @classmethod
    def _presentation(cls, evidence, question):
        candidates = list(reversed(cls._evidence_payloads(evidence)))
        datasets, charts, kpis = [], [], []
        for payload in candidates:
            columns, rows = payload.get("columns"), payload.get("rows")
            if (
                not isinstance(columns, list)
                or not 1 <= len(columns) <= MAX_COLUMNS
                or not isinstance(rows, list)
                or not 1 <= len(rows) <= MAX_ROWS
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
            if all(isinstance(row, list) and len(row) == len(columns) for row in rows):
                rows = [dict(zip(columns, row, strict=True)) for row in rows]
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
            columns, rows, source_row = cls._comparison_rows(columns, rows)
            if len(rows) < MIN_ROWS:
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
            varying = [c for c in categories if len({str(row[c]) for row in rows}) > 1]
            category_options = varying or categories
            category = next((c for c in category_options if "date" in c.lower()), category_options[0])
            metrics = [c for c in numeric if "total" not in c.lower() and not c.lower().endswith("_id")][:1]
            if not metrics:
                # A grouped metric may itself be named total_orders/total_sales.
                metrics = [c for c in numeric if not c.lower().endswith("_id")][:1]
            if not metrics:
                continue
            dataset_id = "sql_results"
            title = f"SQL results · {metrics[0].replace('_', ' ')} by {category.replace('_', ' ')}"[:180]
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
                if c not in metrics
                and "total" in c.lower()
                and rows[0][c] is not None
                and all(row[c] == rows[0][c] for row in rows)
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
            if source_row is not None:
                datasets.append(
                    {"id": "source_row", "title": "Original SQL comparison row", **source_row, "truncated": partial}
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

    async def _deliver(self, message):
        return self._stamp_message(message)

    async def format_answer(self) -> Message:
        answer = self._text(self.answer)
        evidence = self.evidence
        investigation = getattr(self, "investigation_evidence", None)
        if investigation is not None:
            initial_payloads = self._evidence_payloads(evidence)
            followup_payloads = self._evidence_payloads(investigation)
            evidence = "\n".join(
                json.dumps(payload, allow_nan=False) for payload in [*initial_payloads, *followup_payloads]
            )
        presentation = self._presentation(evidence, self._text(self.question))
        if presentation is None:
            self.status = "No compatible successful SQL rows; answer preserved."
            message = self.answer if isinstance(self.answer, Message) else Message(text=answer)
            return await self._deliver(message)
        # Replace a model-produced visualization with data references built here.
        prose = re.sub(r"```jai-visualization[^\S\n]*\r?\n[\s\S]*?\r?\n```", "", answer).strip()
        self.status = f"Rendered {len(presentation['datasets'][0]['rows'])} SQL rows; no additional calls."
        prose = re.sub(
            r"```mermaid[^\S\n]*\r?\n([\s\S]*?)\r?\n```", lambda match: "" if "xychart" in match[1] else match[0], prose
        ).strip()
        # The model sometimes emits a second, text-only bar chart before the
        # structured payload. Keep ordinary code examples, but remove a
        # fenced block that clearly acts as a visual chart once a real chart
        # has been constructed from the executed SQL rows.
        prose = re.sub(
            r"```(?:text)?[^\S\n]*\r?\n([\s\S]*?)\r?\n```",
            lambda match: "" if match[1].count("|") >= 3 or match[1].count("█") >= 3 else match[0],
            prose,
        ).strip()
        prose = re.sub(
            r"(?im)^\s*(?:\*\*)?(?:line|bar|area|pie)\s+chart(?:\s*\(text\))?(?:\*\*)?\s*$",
            "",
            prose,
        ).strip()
        message = self.answer if isinstance(self.answer, Message) else Message(text=answer)
        message.text = (
            prose
            + "\n\n```jai-visualization\n"
            + json.dumps(presentation, ensure_ascii=False, allow_nan=False)
            + "\n```"
        )
        return await self._deliver(message)
