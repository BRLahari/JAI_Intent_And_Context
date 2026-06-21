import type { WorkspaceRunDetail } from "@/controllers/API/queries/workspace";
import { mapWorkspaceRunDetail } from "./workspaceRunDetailMapper";

describe("mapWorkspaceRunDetail", () => {
  it("preserves non-empty guardrail check metadata and omits empty metadata", () => {
    const detail: WorkspaceRunDetail = {
      id: "run-1",
      title: "Run 1",
      status: "RUNNING",
      guardrailChecks: [
        {
          id: "check-policy",
          runId: "run-1",
          name: "PII policy",
          status: "failed",
          detail: "Policy failed",
          metadata: { toolName: "sql_query", policyName: "PII export block" },
        },
        {
          id: "check-empty-metadata",
          runId: "run-1",
          name: "Empty metadata",
          status: "pass",
          detail: "Passed",
          metadata: {},
        },
      ],
    };

    const run = mapWorkspaceRunDetail(detail);

    expect(run.guardrailChecks[0].metadata).toEqual({
      toolName: "sql_query",
      policyName: "PII export block",
    });
    expect(run.guardrailChecks[1]).not.toHaveProperty("metadata");
  });
});
