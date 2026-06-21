import type { WorkspaceRunGuardrailsResponse } from "@/controllers/API/queries/workspace";
import { TEST_AGENT_WORKSPACE_RUN } from "@/pages/AgentWorkspacePage/__fixtures__/agentWorkspaceRunFixtures";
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

  it("derives summary from all passing checks when API summary is empty", () => {
    const apiData: WorkspaceRunGuardrailsResponse = {
      summary: {},
      checks: [
        {
          id: "check-1",
          name: "Prompt injection",
          status: "pass",
          detail: "Safe prompt",
        },
        {
          id: "check-2",
          name: "Grounding",
          status: "pass",
          detail: "Grounded response",
        },
      ],
      events: [],
    };

    expect(normalizeGuardrailsSection({ apiData }).summary).toEqual({
      passed: 2,
      total: 2,
      status: "pass",
    });
  });

  it("derives warning status and excludes warning checks from passed count", () => {
    const apiData: WorkspaceRunGuardrailsResponse = {
      summary: {},
      checks: [
        {
          id: "check-pass",
          name: "Grounding",
          status: "pass",
          detail: "Grounded response",
        },
        {
          id: "check-warning",
          name: "Data policy",
          status: "warning",
          detail: "Needs review",
        },
        {
          id: "check-warn",
          name: "Prompt policy",
          status: "warn",
          detail: "Suspicious instruction",
        },
      ],
      events: [],
    };

    expect(normalizeGuardrailsSection({ apiData }).summary).toEqual({
      passed: 1,
      total: 3,
      status: "warning",
    });
  });

  it("derives failed status from failed events and normalizes warn events to warning", () => {
    const apiData: WorkspaceRunGuardrailsResponse = {
      summary: {},
      checks: [
        {
          id: "check-pass",
          name: "Grounding",
          status: "pass",
          detail: "Grounded response",
        },
      ],
      events: [
        {
          id: "event-warn",
          checkId: "check-pass",
          status: "warn",
          message: "Warning event",
        },
        {
          id: "event-failed",
          checkId: "check-pass",
          status: "failed",
          message: "Failed event",
        },
      ],
    };

    const normalized = normalizeGuardrailsSection({ apiData });

    expect(normalized.summary).toEqual({
      passed: 1,
      total: 1,
      status: "failed",
    });
    expect(normalized.events).toEqual([
      {
        id: "event-warn",
        timestamp: "—",
        status: "warning",
        message: "Warning event",
        checkId: "check-pass",
      },
      {
        id: "event-failed",
        timestamp: "—",
        status: "failed",
        message: "Failed event",
        checkId: "check-pass",
      },
    ]);
  });

  it("respects valid backend summary fields over derived values", () => {
    const apiData: WorkspaceRunGuardrailsResponse = {
      summary: { passed: 4, total: 9, status: "warning" },
      checks: [
        {
          id: "check-pass",
          name: "Grounding",
          status: "pass",
          detail: "Grounded response",
        },
      ],
      events: [
        {
          id: "event-failed",
          checkId: "check-pass",
          status: "failed",
          message: "Failed event",
        },
      ],
    };

    expect(normalizeGuardrailsSection({ apiData }).summary).toEqual({
      passed: 4,
      total: 9,
      status: "warning",
    });
  });

  it("falls back only invalid or missing backend summary fields to derived values", () => {
    const apiData: WorkspaceRunGuardrailsResponse = {
      summary: { passed: 1, total: -1, status: "unknown" },
      checks: [
        {
          id: "check-pass",
          name: "Grounding",
          status: "pass",
          detail: "Grounded response",
        },
        {
          id: "check-warning",
          name: "Data policy",
          status: "warning",
          detail: "Needs review",
        },
      ],
      events: [],
    };

    expect(normalizeGuardrailsSection({ apiData }).summary).toEqual({
      passed: 1,
      total: 2,
      status: "warning",
    });
  });

  it("preserves non-empty check metadata and derives event metadata from the matching check", () => {
    const apiData: WorkspaceRunGuardrailsResponse = {
      summary: {},
      checks: [
        {
          id: "check-policy",
          name: "PII policy",
          status: "failed",
          detail: "Policy failed",
          metadata: {
            toolName: "sql_query",
            policyName: "PII export block",
          },
        },
        {
          id: "check-empty-metadata",
          name: "Empty metadata",
          status: "pass",
          detail: "Passed",
          metadata: {},
        },
      ],
      events: [
        {
          id: "event-policy",
          checkId: "check-policy",
          status: "failed",
          message: "Policy denied tool execution",
        },
        {
          id: "event-own-metadata",
          checkId: "check-policy",
          status: "warning",
          message: "Policy warning",
          metadata: { componentName: "PolicyDecision" },
        },
        {
          id: "event-empty-metadata",
          checkId: "check-empty-metadata",
          status: "pass",
          message: "Passed",
          metadata: {},
        },
      ],
    };

    const normalized = normalizeGuardrailsSection({ apiData });

    expect(normalized.checks[0].metadata).toEqual({
      toolName: "sql_query",
      policyName: "PII export block",
    });
    expect(normalized.checks[1]).not.toHaveProperty("metadata");
    expect(normalized.events[0].metadata).toEqual({
      toolName: "sql_query",
      policyName: "PII export block",
    });
    expect(normalized.events[1].metadata).toEqual({
      componentName: "PolicyDecision",
    });
    expect(normalized.events[2]).not.toHaveProperty("metadata");
  });

  it("falls back to explicit run guardrails when API data is absent", () => {
    expect(
      normalizeGuardrailsSection({ fallbackRun: TEST_AGENT_WORKSPACE_RUN }),
    ).toEqual({
      summary: TEST_AGENT_WORKSPACE_RUN.guardrails,
      checks: TEST_AGENT_WORKSPACE_RUN.guardrailChecks,
      events: TEST_AGENT_WORKSPACE_RUN.guardrailEvents,
    });
  });
});
