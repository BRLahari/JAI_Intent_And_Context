import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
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
  "Untitled trace item",
  "Raw trace event",
  "No event details recorded",
] as const;

const PAGE_ROOT = join(__dirname, "..");

const PRODUCTION_ENTRY_FILES = ["constants.ts", "index.tsx"] as const;
const PRODUCTION_DIRECTORIES = ["components", "hooks"] as const;
const NORMALIZER_FILE_PATTERN = /^normalize.*\.ts$/;
const PRODUCTION_FILE_PATTERN = /\.(ts|tsx)$/;
const TEST_OR_FIXTURE_FILE_PATTERN =
  /(?:^|\/)(?:__tests__|__fixtures__)(?:\/|$)|\.test\.(?:ts|tsx)$/;

const listProductionModulePaths = (directory: string): string[] => {
  const entries = readdirSync(directory, { withFileTypes: true });

  return entries.flatMap((entry) => {
    const path = join(directory, entry.name);

    if (entry.isDirectory()) {
      if (entry.name === "__tests__" || entry.name === "__fixtures__") {
        return [];
      }
      return listProductionModulePaths(path);
    }

    if (
      entry.isFile() &&
      PRODUCTION_FILE_PATTERN.test(entry.name) &&
      !TEST_OR_FIXTURE_FILE_PATTERN.test(path)
    ) {
      return [path];
    }

    return [];
  });
};

const PRODUCTION_MODULES = [
  ...PRODUCTION_ENTRY_FILES.map((fileName) => join(PAGE_ROOT, fileName)),
  ...readdirSync(PAGE_ROOT)
    .filter(
      (fileName) =>
        NORMALIZER_FILE_PATTERN.test(fileName) &&
        !TEST_OR_FIXTURE_FILE_PATTERN.test(fileName),
    )
    .map((fileName) => join(PAGE_ROOT, fileName)),
  ...PRODUCTION_DIRECTORIES.flatMap((directoryName) =>
    listProductionModulePaths(join(PAGE_ROOT, directoryName)),
  ),
] as const;

const readProductionModule = (path: string) => readFileSync(path, "utf8");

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

  it("does not import test fixtures from production AgentWorkspacePage modules", () => {
    const offenders = PRODUCTION_MODULES.filter((path) =>
      readProductionModule(path).includes("__fixtures__"),
    ).map((path) => relative(PAGE_ROOT, path));

    expect(offenders).toEqual([]);
  });
});
