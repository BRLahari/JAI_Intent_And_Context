# JAI response visualizations

The shared workspace conversation and Playground assistant messages render data-only `jai-visualization` fences and `data_visualization` content blocks as SVG bar, line and stacked charts, summary cards and semantic insight callouts. No chart API, plotting service, additional model or dependency is required. Hover/focus inspects exact values; Source data exposes all supplied rows and partial-result warnings. NULL is not converted to zero. Invalid payloads remain readable text.

The contract and size/reference limits live in `src/frontend/src/features/conversation/visualizations/presentation.ts`. Single-series `y` is normalized to `series`; KPI `title` aliases `label`, and omitted KPI tone defaults to neutral. Summary cards require a separate one-row dataset. The renderer validates shape and references; it cannot prove that a model copied database facts correctly. Markdown copy/export retains the JSON contract rather than exporting a chart image.

## Workflow configuration

Saved flow prompts live in the application database, not in this Git checkout. Append `formatter-instructions.md` to the parent's existing final formatter system message. Preserve its accuracy, uncertainty and recommendations policies. Keep the final editor connected to the analysis output and Chat Output. Add the applicable evidence/scope instructions from `agent-instructions.md` to the SQL/analysis agents and query rewriter, including the child SQL agent. Node IDs in that document identify the tested flow; locate equivalent nodes when importing another flow. Do not add a formatting model in the child or extra SQL solely for charts.

Connection credentials and full private flow exports are intentionally excluded. Configure the destination's existing database/model variables; cloning this repository does not copy saved workflows, private data or credentials.

## Duplicate reply handling

The shared timeline reconciles repeated message IDs, prevents a late streaming replay from replacing a completed answer, and collapses identical final assistant replies with the same session/execution identity within one user turn. It preserves different replies, different executions, file attachments and repeated answers following a new user question. This handles replayed events and overlapping output-node records without globally hiding repeated text. A remote machine still needs to pull, rebuild and restart before it receives the fix.

## Validation

From `src/frontend` after installing dependencies:

```sh
node_modules/.bin/jest src/features/conversation/visualizations/__tests__/presentation.test.tsx src/features/conversation/components/__tests__/ConversationTimeline.test.tsx --runInBand
node_modules/.bin/tsc --noEmit -p tsconfig.visualizations.json
```

The standalone type check resolves React declarations directly because the broad project's existing runtime React alias can cause unrelated type errors. Python schema tests are in `src/lfx/tests/unit/schema/test_properties.py`; run them in the isolated lfx test environment. Redacted token counts deserialize as unavailable, rather than failing shared conversation history with HTTP 500. Invalid non-redaction values remain validation errors.

Test the destination workspace with a daily completed-order count chart and a showroom comparison. Check chart values, summary cards and Source data against SQL results. Then reload a completed chat and verify one final reply per question. Browser visual verification and reproduction on the boss's computer were unavailable in this session; automated DOM tests cover the saved line/bar responses and duplicate/replay cases.

## Updating another computer

Pull `main-stage`, install the repository's locked dependencies, build the frontend with the project's normal build process, and restart the JAI application serving that build. A Vite development setup picks up source changes after restarting the dev server. Configure the saved-flow instructions above separately. Do not overwrite that computer's `.env` or database with another machine's files.

Playground renders completed assistant visualization payloads through the same validator and chart components. During streaming, source text remains visible until completion; malformed contracts remain readable. Editing and copying retain the original response. User and audio messages retain their existing rendering.

## Workflow-side deterministic formatter

`components/visualization_formatter.py` defines a custom **JAI Visualization Formatter** component. It uses no LLM, database or network calls. Wire the existing final editor to Final Answer, the existing SQL Agent response to SQL Evidence, and the original Chat Input to Business Question. Connect Visual Answer to Chat Output in place of the editor-to-output edge. Preserve the existing upstream analysis and child-flow wiring.

The component extracts successful SQL JSON evidence, preserves rows/decimals/NULL/truncation, selects one numeric series, and emits a validated presentation fence. SQL total columns can produce a separate one-row summary card. It preserves prose and omits charts when evidence is incompatible. It does not independently verify that a model copied SQL evidence correctly. Ask the SQL agent to preserve actual result JSON and compute requested grouped totals in the same SQL; ask the final editor to omit ASCII charts because this component supplies chart data.

Installed and tested on the live parent `Master-WF-Exp-Mahi`, node `JAIVisualizationFormatter-Viz01`. Verification session: `visualization-formatter-verify-20261024`; run `fe9943f7-7159-4a82-bcf5-b60d66f09c51`. The completed live run produced daily counts 6,6,6,5,6,6,5 and total 40 with one SQL call and zero child calls. Frontend deployment is still required to turn the payload into visible interactive charts; adding this node does not deploy frontend assets. Direct browser inspection was blocked by saved permissions.
