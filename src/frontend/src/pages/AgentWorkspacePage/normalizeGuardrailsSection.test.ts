import type { WorkspaceRunGuardrailsResponse } from "@/controllers/API/queries/workspace";
import { MOCK_AGENT_WORKSPACE_RUN } from "./__fixtures__/agentWorkspaceRunFixtures";
import { normalizeGuardrailsSection } from "./normalizeGuardrailsSection";

describe("normalizeGuardrailsSection", () => {
  it("maps API summary, checks, and events to the normalized section shape", () => {
    const apiData: WorkspaceRunGuardrailsResponse = {
      summary: { passed: 2, total: 3, status: "warning" },
      checks: [
        {
          id: "check-1",
          name: "Prompt injection",
          status: "warn",
          detail: "Suspicious instruction detected",
        },
        {
          id: "check-2",
          name: "Grounding",
          status: "pass",
          detail: null,
        },
      ],
      events: [
        {
          id: "event-1",
          checkId: "check-1",
          createdAt: "2026-06-08T12:00:00Z",
          status: "failed",
          message: "Guardrail blocked unsafe prompt",
        },
      ],
    };

    expect(normalizeGuardrailsSection({ apiData })).toEqual({
      summary: { passed: 2, total: 3, status: "warning" },
      checks: [
        {
          id: "check-1",
          name: "Prompt injection",
          status: "warn",
          detail: "Suspicious instruction detected",
        },
        {
          id: "check-2",
          name: "Grounding",
          status: "pass",
          detail: "—",
        },
      ],
      events: [
        {
          id: "event-1",
          timestamp: "2026-06-08T12:00:00Z",
          status: "failed",
          message: "Guardrail blocked unsafe prompt",
          checkId: "check-1",
        },
      ],
    });
  });

  it("falls back to explicit run guardrails when API data is absent", () => {
    expect(
      normalizeGuardrailsSection({ fallbackRun: MOCK_AGENT_WORKSPACE_RUN }),
    ).toEqual({
      summary: MOCK_AGENT_WORKSPACE_RUN.guardrails,
      checks: MOCK_AGENT_WORKSPACE_RUN.guardrailChecks,
      events: MOCK_AGENT_WORKSPACE_RUN.guardrailEvents,
    });
  });
});
