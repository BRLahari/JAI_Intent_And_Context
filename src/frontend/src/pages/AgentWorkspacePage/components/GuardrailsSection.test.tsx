import { fireEvent, render, screen } from "@testing-library/react";

import type { WorkspaceRunGuardrailsResponse } from "@/controllers/API/queries/workspace";
import { normalizeGuardrailsSection } from "../normalizeGuardrailsSection";
import { workspaceLightTheme } from "../theme";
import type { NormalizedGuardrails } from "../types";
import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { GuardrailsSection } from "./GuardrailsSection";

const buildGuardrails = (
  overrides: Partial<NormalizedGuardrails> = {},
): NormalizedGuardrails => ({
  summary: { passed: 2, total: 4, status: "warning" },
  checks: [
    {
      id: "check-pass",
      name: "Passed policy",
      status: "pass",
      detail: "Policy passed",
    },
    {
      id: "check-warn",
      name: "Warn policy",
      status: "warn",
      detail: "Policy warned",
    },
    {
      id: "check-warning",
      name: "Warning policy",
      status: "warning",
      detail: "Policy warning",
    },
    {
      id: "check-failed",
      name: "Failed policy",
      status: "failed",
      detail: "Policy failed",
    },
  ],
  events: [
    {
      id: "event-api-1",
      timestamp: "2026-06-08T12:00:00Z",
      status: "warning",
      message: "API guardrail feed item",
      checkId: "check-warning",
    },
  ],
  ...overrides,
});

describe("GuardrailsSection", () => {
  it("renders summary, checks, and events from normalized API data", () => {
    render(
      <GuardrailsSection
        section={{ data: buildGuardrails(), isLoading: false }}
        theme={workspaceLightTheme}
      />,
    );

    expect(screen.getByText("Policy & Guardrail Center")).toBeInTheDocument();
    expect(
      screen.queryByText("Prompt Security Center"),
    ).not.toBeInTheDocument();
    expect(screen.getByText("2/4")).toBeInTheDocument();
    expect(screen.getByText("warning")).toBeInTheDocument();
    expect(screen.getByText("Passed policy")).toBeInTheDocument();
    expect(screen.getByText("Warn policy")).toBeInTheDocument();
    expect(screen.getByText("Warning policy")).toBeInTheDocument();
    expect(screen.getByText("Failed policy")).toBeInTheDocument();
    expect(screen.getByText("API guardrail feed item")).toBeInTheDocument();
    expect(screen.getByText("check-warning")).toBeInTheDocument();
  });

  it("renders derived 3/3 summary when the API summary is absent", () => {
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
        {
          id: "check-3",
          name: "Data policy",
          status: "pass",
          detail: "No sensitive data exposed",
        },
      ],
      events: [],
    };

    render(
      <GuardrailsSection
        section={{
          data: normalizeGuardrailsSection({ apiData }),
          isLoading: false,
        }}
        theme={workspaceLightTheme}
      />,
    );

    expect(screen.getByText("3/3")).toBeInTheDocument();
    expect(screen.queryByText("0/3")).not.toBeInTheDocument();
  });

  it("renders pass, warn, warning, and failed status pills", () => {
    render(
      <GuardrailsSection
        section={{ data: buildGuardrails(), isLoading: false }}
        theme={workspaceLightTheme}
      />,
    );

    expect(screen.getAllByText("pass")).toHaveLength(1);
    expect(screen.getAllByText("warn")).toHaveLength(3);
    expect(screen.getAllByText("fail")).toHaveLength(1);
  });

  it("renders loading, error retry, empty, and local-shell states", () => {
    const onRetry = jest.fn();
    const { rerender } = render(
      <GuardrailsSection
        section={{ isLoading: true }}
        theme={workspaceLightTheme}
      />,
    );

    expect(
      screen.getByTestId("guardrails-section-loading"),
    ).toHaveAccessibleName("Loading guardrails");

    rerender(
      <GuardrailsSection
        section={{ isLoading: false, error: "Guardrails unavailable", onRetry }}
        theme={workspaceLightTheme}
      />,
    );

    expect(screen.getByTestId("guardrails-section-error")).toHaveTextContent(
      "Guardrails unavailable",
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    rerender(
      <GuardrailsSection
        section={{
          data: buildGuardrails({ checks: [], events: [] }),
          isLoading: false,
        }}
        theme={workspaceLightTheme}
      />,
    );

    expect(screen.getByTestId("guardrails-section-empty")).toHaveTextContent(
      "No policies configured for this run.",
    );

    rerender(
      <GuardrailsSection
        section={{
          data: buildGuardrails({ checks: [], events: [] }),
          isLoading: false,
        }}
        theme={workspaceLightTheme}
        fallbackRun={{ ...TEST_AGENT_WORKSPACE_RUN, status: "failed" }}
      />,
    );

    expect(screen.getByTestId("guardrails-section-empty")).toHaveTextContent(
      "Guardrails are unavailable because the run failed before policy checks completed.",
    );

    rerender(
      <GuardrailsSection
        section={{ isLoading: false }}
        theme={workspaceLightTheme}
      />,
    );

    expect(
      screen.getByTestId("guardrails-section-local-shell"),
    ).toHaveTextContent("Run data will appear after first execution.");
  });

  it("renders failed policy events with safe allowed metadata", () => {
    render(
      <GuardrailsSection
        section={{
          data: buildGuardrails({
            checks: [
              {
                id: "check-failed",
                name: "Revenue export policy",
                status: "failed",
                detail: "Policy denied tool execution",
                metadata: {
                  toolName: "sql_query",
                  policyName: "PII export block",
                  componentName: "PolicyDecision",
                  rawPayload: "SELECT * FROM secret_table",
                },
              },
            ],
            events: [
              {
                id: "event-denied",
                timestamp: "2026-06-08T12:01:00Z",
                status: "failed",
                message: "Policy denied tool execution",
                checkId: "check-failed",
                metadata: {
                  toolName: "sql_query",
                  policyName: "PII export block",
                  componentName: "PolicyDecision",
                  rawPayload: "SELECT * FROM secret_table",
                },
              },
            ],
          }),
          isLoading: false,
        }}
        theme={workspaceLightTheme}
      />,
    );

    expect(
      screen.getByText(
        "Policy denied tool execution · Tool: sql_query · Policy: PII export block · Component: PolicyDecision",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Policy denied tool execution"),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Tool: sql_query")).toHaveLength(1);
    expect(screen.getAllByText("Policy: PII export block")).toHaveLength(1);
    expect(screen.getAllByText("Component: PolicyDecision")).toHaveLength(1);
    expect(screen.getAllByText("fail")).toHaveLength(2);
    expect(
      screen.queryByText("SELECT * FROM secret_table"),
    ).not.toBeInTheDocument();
  });

  it("does not render the former static GUARDRAIL_EVENT_FEED copy", () => {
    render(
      <GuardrailsSection
        section={{ data: buildGuardrails(), isLoading: false }}
        theme={workspaceLightTheme}
      />,
    );

    expect(
      screen.queryByText("schema.chart_spec → missing `unit`"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("dlp.scan output → ok")).not.toBeInTheDocument();
  });
});
