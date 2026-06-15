import { fireEvent, render, screen } from "@testing-library/react";
import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { workspaceDarkTheme } from "../theme";
import type { AgentWorkspaceRun, InspectorSectionMap } from "../types";
import { BlockedSection } from "./BlockedSection";
import { RunInspectorPanel } from "./RunInspectorPanel";

const buildRun = (
  overrides: Partial<AgentWorkspaceRun> = {},
): AgentWorkspaceRun => ({
  ...TEST_AGENT_WORKSPACE_RUN,
  approval: {
    ...TEST_AGENT_WORKSPACE_RUN.approval,
    id: "approval-pending-1",
    pendingCount: 1,
    title: "Approval — post exec brief",
  },
  ...overrides,
});

const inspectorSections: InspectorSectionMap = {
  overview: {
    data: TEST_AGENT_WORKSPACE_RUN,
    isLoading: false,
  },
  guardrails: { isLoading: false },
  evidence: { isLoading: false },
  trace: { isLoading: false },
  memory: { isLoading: false },
  ops: { isLoading: false },
};

describe("BlockedSection approval actions", () => {
  it("renders approval buttons only for a pending real approval id", () => {
    const { rerender } = render(
      <BlockedSection run={buildRun()} theme={workspaceDarkTheme} />,
    );

    expect(screen.getByRole("button", { name: "Approve" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Deny" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Review" })).toBeVisible();

    rerender(
      <BlockedSection
        run={buildRun({
          approval: {
            ...TEST_AGENT_WORKSPACE_RUN.approval,
            id: "approval-pending-1",
            pendingCount: 0,
          },
        })}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.queryByRole("button", { name: "Approve" }),
    ).not.toBeInTheDocument();

    rerender(
      <BlockedSection
        run={buildRun({
          approval: {
            ...TEST_AGENT_WORKSPACE_RUN.approval,
            id: "approval-none",
            pendingCount: 1,
          },
        })}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.queryByRole("button", { name: "Approve" }),
    ).not.toBeInTheDocument();
  });

  it("calls the unified resolve handler with each approval action", () => {
    const onResolveApproval = jest.fn();

    render(
      <BlockedSection
        run={buildRun()}
        theme={workspaceDarkTheme}
        onResolveApproval={onResolveApproval}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(screen.getByRole("button", { name: "Deny" }));
    fireEvent.click(screen.getByRole("button", { name: "Review" }));

    expect(onResolveApproval).toHaveBeenNthCalledWith(
      1,
      "approval-pending-1",
      "approve",
    );
    expect(onResolveApproval).toHaveBeenNthCalledWith(
      2,
      "approval-pending-1",
      "deny",
    );
    expect(onResolveApproval).toHaveBeenNthCalledWith(
      3,
      "approval-pending-1",
      "review",
    );
  });

  it("disables all approval buttons while any approval action is in-flight", () => {
    render(
      <BlockedSection
        run={buildRun()}
        theme={workspaceDarkTheme}
        onResolveApproval={jest.fn()}
        actionState={{ approve: true }}
      />,
    );

    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Deny" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Review" })).toBeDisabled();
  });

  it("renders nearby approval resolve errors", () => {
    render(
      <BlockedSection
        run={buildRun()}
        theme={workspaceDarkTheme}
        actionError={new Error("Unable to resolve approval.")}
      />,
    );

    expect(screen.getByText("Unable to resolve approval.")).toBeVisible();
  });
});

describe("RunInspectorPanel overview approval actions", () => {
  it("passes approval action handlers and state into the overview blocked section", () => {
    const onResolveApproval = jest.fn();

    render(
      <RunInspectorPanel
        run={buildRun()}
        sessionState="persisted-run"
        sections={inspectorSections}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="overview"
        onTabChange={jest.fn()}
        actions={{ approval: { onResolve: onResolveApproval } }}
        actionState={{
          approval: {
            deny: true,
            error: "Approval resolve failed.",
          },
        }}
      />,
    );

    expect(screen.getByText("Approval resolve failed.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Deny" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Review" })).toBeDisabled();
  });
});
