from langchain_core.tools import StructuredTool
from lfx.helpers import run_flow
from copy import deepcopy
from datetime import datetime
from typing import Any

from lfx.base.tools.run_flow import RunFlowBaseComponent
from lfx.log.logger import logger
from lfx.schema.data import Data
from lfx.schema.dotdict import dotdict
from lfx.io import MessageTextInput


class RunFlowComponent(RunFlowBaseComponent):
    display_name = "Run Flow"
    description = (
        "Executes another flow from within the same project. Can also be used as a tool for agents."
        " \n **Select a Flow to use the tool mode**"
    )
    documentation: str = "https://docs.langflow.org/run-flow"
    beta = True
    name = "RunFlow"
    icon = "Workflow"

    # Keep the concrete class templates detached from the base-class templates;
    # Component.__init__ still makes the per-instance copies used at runtime.
    inputs = deepcopy(RunFlowBaseComponent.get_base_inputs()) + [MessageTextInput(name="request_scope", display_name="Original Request Scope", required=False)]
    outputs = deepcopy(RunFlowBaseComponent.get_base_outputs())

    async def _get_tools(self):
        def checked_child_output(value):
            import json
            import re
            payloads = []
            saw_sql_tool = False
            for raw_block in getattr(value, "content_blocks", []) or []:
                block = raw_block.model_dump() if hasattr(raw_block, "model_dump") else raw_block
                if not isinstance(block, dict):
                    continue
                for raw_item in block.get("contents", []):
                    item = raw_item.model_dump() if hasattr(raw_item, "model_dump") else raw_item
                    if not isinstance(item, dict) or item.get("type") != "tool_use" or item.get("name") != "run_sql_query" or item.get("error"):
                        continue
                    saw_sql_tool = True
                    output = item.get("output")
                    if hasattr(output, "model_dump"):
                        output = output.model_dump()
                    output = output.get("content", "") if isinstance(output, dict) else output
                    if isinstance(output, str):
                        try:
                            payload = json.loads(output)
                            if isinstance(payload, dict) and payload.get("status") == "SUCCESS" and payload.get("executed_query"):
                                payloads.append(payload)
                        except ValueError:
                            pass
            if not payloads:
                return json.dumps({"status": "NO_EXECUTED_SQL_EVIDENCE", "message": "The child did not return successful SQL tool evidence."}) if saw_sql_tool else None
            latest = payloads[-1]
            scope = str(getattr(self, "request_scope", "") or "")
            if latest.get("rows") == []:
                for short_name in re.findall(r"\bshowroom_name\s*=\s*'([^']+)'", latest["executed_query"], flags=re.IGNORECASE):
                    requested = re.search(re.escape(short_name) + r"\s+Showroom\b", scope, flags=re.IGNORECASE)
                    if requested:
                        return json.dumps({"status": "EVIDENCE_SCOPE_MISMATCH", "requested_entity": requested[0], "queried_entity": short_name, "message": "The empty result used a shortened entity name, so it does not establish missing records. Resolve the exact requested entity before interpreting absence.", "executed_query": latest["executed_query"]})
            return "\n\n".join("```json\n" + json.dumps(payload, allow_nan=False) + "\n```" for payload in payloads)

        async def investigate(question: str) -> str:
            """Execute a complete natural-language follow-up business question in the SQL investigation subflow."""
            if not question.strip():
                raise ValueError("A non-empty investigation question is required")
            scope = str(getattr(self, "request_scope", "") or "").strip()
            if scope:
                question = ("ORIGINAL BUSINESS REQUEST (authoritative entity names and dates; do not broaden the requested follow-up):\n"
                            + scope + "\n\nSPECIFIC FOLLOW-UP EVIDENCE GAP:\n" + question)
            # A fresh graph and explicit question avoid nested tweak-schema input loss
            # and accidental reuse of outputs from an older or empty question.
            graph = await self.get_graph(
                flow_name_selected=self.flow_name_selected,
                flow_id_selected=self.flow_id_selected,
            )
            for vertex in graph.vertices:
                if vertex.id == "ChatInput-jprET":
                    vertex.update_raw_params({"input_value": question}, overwrite=True)
            outputs = await run_flow(
                inputs=[{"components": ["ChatInput-jprET"], "input_value": question, "type": "chat"}],
                flow_id=self.flow_id_selected,
                flow_name=self.flow_name_selected,
                user_id=self.user_id,
                session_id=self.session_id,
                output_type="any",
                graph=graph,
            )
            for run in outputs or []:
                for result in run.outputs or []:
                    if result and result.component_id == "ChatOutput-AMuZ7":
                        for value in (result.results or {}).values():
                            checked = checked_child_output(value)
                            if checked is not None:
                                return checked
                            if hasattr(value, "get_text"):
                                return value.get_text()
                            if isinstance(value, str):
                                return value
            raise ValueError("Investigation subflow returned no Chat Output evidence")

        return [StructuredTool.from_function(
            coroutine=investigate,
            name="JAI-SQL-Investigation-Subflow_tool",
            tags=["JAI-SQL-Investigation-Subflow_tool"],
            description="Run the SQL investigation subflow with a complete question including entity, dates and missing evidence. Returns actual SQL JSON evidence. The question argument is required.",
        )]

    async def update_build_config(
        self,
        build_config: dotdict,
        field_value: Any,
        field_name: str | None = None,
    ):
        missing_keys = [key for key in self.default_keys if key not in build_config]
        for key in missing_keys:  # TODO: create a defaults dict to avoid hardcoding the defaults here
            if key == "flow_name_selected":
                build_config[key] = {"options": [], "options_metadata": [], "value": None}
            elif key == "flow_id_selected":
                build_config[key] = {"value": None}
            elif key == "cache_flow":
                build_config[key] = {"value": False}
            else:
                build_config[key] = {}
        self._apply_frontend_node_context(build_config)
        if field_name == "flow_name_selected" and (build_config.get("is_refresh", False) or field_value is None):
            # refresh button was clicked or componented was initialized, so list the flows
            options = await self._alist_flows_for_refresh()
            build_config["flow_name_selected"]["options"] = [flow.data["name"] for flow in options]
            build_config["flow_name_selected"]["options_metadata"] = []
            for flow in options:
                # populate options_metadata
                build_config["flow_name_selected"]["options_metadata"].append(
                    {"id": flow.data["id"], "updated_at": flow.data["updated_at"]}
                )
                # update selected flow if it is stale
                if str(flow.data["id"]) == self.flow_id_selected:
                    await self.check_and_update_stale_flow(flow, build_config)
        elif field_name in {"flow_name_selected", "flow_id_selected"} and field_value is not None:
            # flow was selected by name or id, so get the flow and update the bcfg
            try:
                # derive flow id if the field_name is flow_name_selected
                build_config["flow_id_selected"]["value"] = (
                    self.get_selected_flow_meta(build_config, "id") or build_config["flow_id_selected"]["value"]
                )
                updated_at = self.get_selected_flow_meta(build_config, "updated_at")
                await self.load_graph_and_update_cfg(
                    build_config, build_config["flow_id_selected"]["value"], updated_at
                )
            except Exception as e:
                msg = f"Error building graph for flow {field_value}"
                await logger.aexception(msg)
                raise RuntimeError(msg) from e

        return build_config

    @staticmethod
    def _get_build_config_value(build_config: dotdict, key: str) -> Any:
        value = build_config.get(key)
        if isinstance(value, dict):
            return value.get("value")
        return value

    def _apply_frontend_node_context(self, build_config: dotdict) -> None:
        frontend_flow_id = self._get_build_config_value(build_config, "_frontend_node_flow_id")
        if frontend_flow_id:
            self._frontend_node_flow_id = frontend_flow_id

        frontend_folder_id = self._get_build_config_value(build_config, "_frontend_node_folder_id")
        if frontend_folder_id:
            self._frontend_node_folder_id = frontend_folder_id

    async def _alist_flows_for_refresh(self) -> list[Data]:
        if self._get_runtime_or_frontend_node_attr("flow_id"):
            return await self.alist_flows_by_flow_folder()
        if self._get_runtime_or_frontend_node_attr("folder_id"):
            return await self.alist_flows_by_folder_id()
        return []

    def get_selected_flow_meta(self, build_config: dotdict, field: str) -> dict:
        """Get the selected flow's metadata from the build config."""
        return build_config.get("flow_name_selected", {}).get("selected_metadata", {}).get(field)

    async def load_graph_and_update_cfg(
        self,
        build_config: dotdict,
        flow_id: str,
        updated_at: str | datetime,
    ) -> None:
        """Load a flow's graph and update the build config."""
        graph = await self.get_graph(
            flow_id_selected=flow_id,
            updated_at=self.get_str_isots(updated_at),
        )
        self.update_build_config_from_graph(build_config, graph)

    def should_update_stale_flow(self, flow: Data, build_config: dotdict) -> bool:
        """Check if the flow should be updated."""
        return (
            (updated_at := self.get_str_isots(flow.data["updated_at"]))  # true updated_at date just fetched from db
            and (stale_at := self.get_selected_flow_meta(build_config, "updated_at"))  # outdated date in bcfg
            and self._parse_timestamp(updated_at) > self._parse_timestamp(stale_at)  # stale flow condition
        )

    async def check_and_update_stale_flow(self, flow: Data, build_config: dotdict) -> None:
        """Check if the flow should be updated and update it if necessary."""
        # TODO: improve contract/return value
        if self.should_update_stale_flow(flow, build_config):
            await self.load_graph_and_update_cfg(
                build_config,
                flow.data["id"],
                flow.data["updated_at"],
            )

    def get_str_isots(self, date: datetime | str) -> str:
        """Get a string timestamp from a datetime or string."""
        return date.isoformat() if hasattr(date, "isoformat") else date
