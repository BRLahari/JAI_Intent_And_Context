import { readFileSync } from "node:fs";
import { join } from "node:path";
import * as mainPanels from "../components/main-panels";
import { RunInspectorPanel } from "../components/RunInspectorPanel";
import { RunMainPanel } from "../components/RunMainPanel";

const STATIC_MOCK_TOKENS = [
  "GUARDRAIL_EVENT_FEED",
  "EVIDENCE_SUMMARY_METRICS",
  "EVIDENCE_FRESHNESS",
  "TRACE_TIMELINE_ITEMS",
  "TRACE_HANDOFF_ITEMS",
  "MEMORY_SAFETY_ITEMS",
  "OPS_SIGNALS",
  "Snowflake",
  "Trace event",
] as const;

const PRODUCTION_MODULES = [
  "../components/RunInspectorPanel.tsx",
  "../components/RunMainPanel.tsx",
  "../components/main-panels/MainEvidencePanel.tsx",
  "../components/main-panels/MainGuardrailsPanel.tsx",
  "../components/main-panels/MainMemoryPanel.tsx",
  "../components/main-panels/MainOpsPanel.tsx",
  "../components/main-panels/MainTracePanel.tsx",
  "../components/main-panels/index.ts",
] as const;

const readProductionModule = (relativePath: string) =>
  readFileSync(join(__dirname, relativePath), "utf8");

describe("Agent workspace production static mock dependencies", () => {
  it("imports the production inspector and main panel modules without fixture constants", () => {
    expect(RunInspectorPanel).toBeDefined();
    expect(RunMainPanel).toBeDefined();
    expect(mainPanels.MainEvidencePanel).toBeDefined();
    expect(mainPanels.MainGuardrailsPanel).toBeDefined();
    expect(mainPanels.MainMemoryPanel).toBeDefined();
    expect(mainPanels.MainOpsPanel).toBeDefined();
    expect(mainPanels.MainTracePanel).toBeDefined();

    const productionSource =
      PRODUCTION_MODULES.map(readProductionModule).join("\n");

    for (const token of STATIC_MOCK_TOKENS) {
      expect(productionSource).not.toContain(token);
    }
  });
});
