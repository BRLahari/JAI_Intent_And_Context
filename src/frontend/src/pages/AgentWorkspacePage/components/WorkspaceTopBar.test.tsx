import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, fireEvent, render, screen, within } from "@testing-library/react";

import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { workspaceDarkTheme, workspaceLightTheme } from "../theme";
import { WorkspaceTopBar } from "./WorkspaceTopBar";

describe("WorkspaceTopBar", () => {
  it.each([
    [0, "0", "success"],
    [499999, "500.0K", "success"],
    [500000, "500K", "warning"],
    [999999, "1000.0K", "warning"],
    [1000000, "1M", "error"],
  ] as const)(
    "renders accumulated usage of %s tokens as %s without a status label or dot",
    (totalTokens, count, color) => {
      render(
        <WorkspaceTopBar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
          usageWindowOnly
          usageWindowSummary={{
            totalTokens,
            agentWorkingTimeMs: 0,
            windowHours: 24,
          }}
        />,
      );
      const counter = screen.getByLabelText(
        "Accumulated token consumption across all your runs in the last 24 hours",
      );
      expect(counter).toHaveStyle({ color: workspaceDarkTheme[color] });
      expect(counter.textContent).toBe(`Tokens · 24h ${count}`);
      expect(counter.querySelector('[aria-hidden="true"]')).toBeNull();
      expect(counter).toHaveAttribute(
        "title",
        expect.stringContaining(
          "Green: below 500,000. Amber: 500,000–999,999. Red: 1,000,000 or more. Display thresholds; usage refreshes every minute.",
        ),
      );
    },
  );

  it.each([undefined, 0, 500000, 1000000])(
    "omits the ten-minute indicator and tooltip for usage %s",
    (tenMinuteTokens) => {
      render(
        <WorkspaceTopBar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
          usageWindowOnly
          tenMinuteTokens={tenMinuteTokens}
        />,
      );
      expect(screen.queryByText(/Tokens · 10m/)).not.toBeInTheDocument();
      expect(
        screen.queryByLabelText("Token consumption in the last 10 minutes"),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByTitle(/rolling last 10 minutes/),
      ).not.toBeInTheDocument();
    },
  );

  it("labels run context and explains missing environment and tenant values", () => {
    render(
      <WorkspaceTopBar
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
          environment: "—",
          scope: "user",
          tenant: "—",
          display: undefined,
        }}
        theme={workspaceDarkTheme}
      />,
    );
    expect(
      screen.queryByText("Environment · Not recorded"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Scope · user")).not.toBeInTheDocument();
    expect(screen.queryByText("Tenant · Not recorded")).not.toBeInTheDocument();
  });

  it.each([
    [0, "Normal", "success"],
    [7.99, "Normal", "success"],
    [8, "Elevated", "warning"],
    [16, "High", "error"],
  ] as const)("colors %s active agent hours as %s", (hours, level, color) => {
    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        usageWindowSummary={{
          totalTokens: 0,
          agentWorkingTimeMs: hours * 3600000,
          windowHours: 24,
        }}
      />,
    );
    const counter = screen.getByLabelText(
      "Total Agent working time in the last 24 hours",
    );
    expect(counter).toHaveStyle({ color: workspaceDarkTheme[color] });
    expect(within(counter).getByText(level)).toBeInTheDocument();
  });

  it("uses daily interaction time instead of a long-lived run duration", () => {
    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        dailyInteractionTimeMs={60000}
        usageWindowSummary={{
          totalTokens: 0,
          agentWorkingTimeMs: 86400000,
          windowHours: 24,
        }}
      />,
    );
    const counter = screen.getByLabelText(
      "Time interacting with JAI today · resets at midnight IST",
    );
    expect(counter).toHaveTextContent("Agent active · Today 0H:01M");
    expect(counter).toHaveTextContent("Normal");
    expect(counter).toHaveAttribute(
      "title",
      expect.stringContaining("idle tab time is excluded"),
    );
  });

  it("labels accumulated 24-hour tokens and never substitutes session usage while loading", () => {
    const { rerender } = render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        usageWindowOnly
      />,
    );
    const counter = screen.getByLabelText(
      "Accumulated token consumption across all your runs in the last 24 hours",
    );
    expect(counter).toHaveTextContent("Tokens · 24h —");
    rerender(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        usageWindowOnly
        usageWindowSummary={{
          totalTokens: 0,
          agentWorkingTimeMs: 0,
          windowHours: 24,
        }}
      />,
    );
    expect(counter).toHaveTextContent("Tokens · 24h 0");
    rerender(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        usageWindowOnly
        usageWindowSummary={{
          totalTokens: 15000,
          agentWorkingTimeMs: 0,
          windowHours: 24,
        }}
      />,
    );
    expect(counter).toHaveTextContent("Tokens · 24h 15K");
  });

  it("holds new completion green for five seconds, then clears to No task", () => {
    jest.useFakeTimers();
    try {
      const { rerender } = render(
        <WorkspaceTopBar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
        />,
      );
      const completed = {
        ...TEST_AGENT_WORKSPACE_RUN,
        status: "COMPLETED" as const,
        stages: TEST_AGENT_WORKSPACE_RUN.stages.map((stage) => ({
          ...stage,
          status: "DONE" as const,
        })),
      };
      rerender(<WorkspaceTopBar run={completed} theme={workspaceDarkTheme} />);
      expect(screen.getByText("COMPLETED")).toBeInTheDocument();
      expect(screen.getByLabelText("Plan stage, done")).toBeInTheDocument();
      act(() => {
        jest.advanceTimersByTime(4999);
      });
      expect(screen.getByLabelText("Plan stage, done")).toBeInTheDocument();
      rerender(
        <WorkspaceTopBar run={{ ...completed }} theme={workspaceDarkTheme} />,
      );
      act(() => {
        jest.advanceTimersByTime(1);
      });
      expect(screen.getByText("No task")).toBeInTheDocument();
      expect(screen.getByLabelText("Plan stage, pending")).toBeInTheDocument();
    } finally {
      jest.useRealTimers();
    }
  });

  it("restores running stages if another task starts during the green hold", () => {
    jest.useFakeTimers();
    try {
      const { rerender } = render(
        <WorkspaceTopBar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
        />,
      );
      rerender(
        <WorkspaceTopBar
          run={{ ...TEST_AGENT_WORKSPACE_RUN, status: "COMPLETED" }}
          theme={workspaceDarkTheme}
        />,
      );
      expect(screen.getByText("COMPLETED")).toBeInTheDocument();
      rerender(
        <WorkspaceTopBar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
        />,
      );
      expect(screen.getByLabelText("Tool stage, active")).toBeInTheDocument();
      act(() => {
        jest.advanceTimersByTime(5000);
      });
      expect(screen.queryByText("No task")).not.toBeInTheDocument();
    } finally {
      jest.useRealTimers();
    }
  });

  it.each(["COMPLETED", "FAILED", "PENDING"] as const)(
    "shows No task and hollow stages for an idle %s run",
    (status) => {
      const run = {
        ...TEST_AGENT_WORKSPACE_RUN,
        status,
        stages: TEST_AGENT_WORKSPACE_RUN.stages.map((stage) => ({
          ...stage,
          status: "DONE" as const,
        })),
      };
      const { container } = render(
        <WorkspaceTopBar run={run} theme={workspaceDarkTheme} />,
      );
      expect(screen.getByText("No task")).toBeInTheDocument();
      for (const label of [
        "Plan",
        "Retrieve",
        "Reason",
        "Tool",
        "Validate",
        "Respond",
      ]) {
        expect(
          screen.getByLabelText(`${label} stage, pending`),
        ).toBeInTheDocument();
      }
      expect(
        container.querySelectorAll(".workspace-stage-liquid"),
      ).toHaveLength(0);
      container
        .querySelectorAll(".workspace-stage-fill")
        .forEach((fill) => expect(fill).toHaveStyle({ width: "0%" }));
      expect(screen.queryByText("✓")).not.toBeInTheDocument();
      expect(run.stages.every((stage) => stage.status === "DONE")).toBe(true);
    },
  );

  it("shows No task for an empty local shell and restores live stages when work begins", () => {
    const { rerender } = render(
      <WorkspaceTopBar
        run={{ ...TEST_AGENT_WORKSPACE_RUN, stages: [] }}
        theme={workspaceDarkTheme}
      />,
    );
    expect(screen.getByText("No task")).toBeInTheDocument();
    rerender(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );
    expect(screen.queryByText("No task")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Tool stage, active")).toBeInTheDocument();
  });

  it("renders summary-derived approvals, notifications, ordered stages, and formatted metrics", () => {
    const summaryMergedRun = {
      ...TEST_AGENT_WORKSPACE_RUN,
      display: {
        ...TEST_AGENT_WORKSPACE_RUN.display,
        topBarTitle: "Summary TopBar title",
        statusText: "BLOCKED" as const,
        metricsText: {
          step: "step 6/9",
          elapsed: "00:01:42",
          events: "∞ 1,024",
          p95: "p95 815ms",
          tokens: "token 9,876",
          cost: "$ 12.34",
        },
        notificationAttentionCount: 7,
      },
      status: "BLOCKED" as const,
      stages: [
        { id: "respond", label: "Respond", status: "PENDING" as const },
        { id: "tool", label: "Tool", status: "ACTIVE" as const },
        { id: "validate", label: "Validate", status: "BLOCKED" as const },
        { id: "plan", label: "Plan", status: "DONE" as const },
        { id: "reason", label: "Reason", status: "DONE" as const },
        { id: "retrieve", label: "Retrieve", status: "DONE" as const },
      ],
    };

    render(
      <WorkspaceTopBar
        run={summaryMergedRun}
        theme={workspaceLightTheme}
        approvalPendingCount={2}
      />,
    );

    const front = screen.getByLabelText("Top bar run context");
    const orderedStageLabels = within(front)
      .getAllByText(/^(Plan|Retrieve|Reason|Tool|Validate|Respond)$/)
      .map((item) => item.textContent);

    expect(orderedStageLabels).toEqual([
      "Plan",
      "Retrieve",
      "Reason",
      "Tool",
      "Validate",
      "Respond",
    ]);
    expect(within(front).getByLabelText("Tool stage, active")).toHaveAttribute(
      "aria-current",
      "step",
    );
    expect(
      within(front).queryByText("Summary TopBar title"),
    ).not.toBeInTheDocument();
    expect(
      within(front).queryByText(summaryMergedRun.title),
    ).not.toBeInTheDocument();
    ["6/9", "00:01:42", "1,024", "815ms", "token 9,876", "12.34"].forEach(
      (metricText) => {
        expect(within(front).getByText(metricText)).toBeInTheDocument();
      },
    );

    expect(
      screen.getByRole("button", {
        name: "Open approvals, 2 approvals pending",
      }),
    ).toHaveTextContent("2 approvals pending");
    const notificationsButton = screen.getByRole("button", {
      name: "Open notifications, 7 attention items",
    });
    expect(within(notificationsButton).getByText("7")).toBeInTheDocument();
  });

  it("uses usage window summary before selected session token usage", () => {
    const run = {
      ...TEST_AGENT_WORKSPACE_RUN,
      display: {
        ...TEST_AGENT_WORKSPACE_RUN.display,
        metricsText: {
          ...TEST_AGENT_WORKSPACE_RUN.display?.metricsText,
          tokens: "token 9,876",
        },
      },
    };

    render(
      <WorkspaceTopBar
        run={run}
        theme={workspaceLightTheme}
        sessionTokenUsage={{
          inputTokens: 400,
          outputTokens: 1100,
          totalTokens: 1500,
          messageCount: 2,
          hasUsage: true,
        }}
        usageWindowSummary={{
          totalTokens: 40000,
          agentWorkingTimeMs: (6 * 60 + 30) * 60_000,
          windowHours: 24,
        }}
      />,
    );

    const front = screen.getByLabelText("Top bar run context");
    expect(within(front).getByText("token 40K")).toBeInTheDocument();
    expect(
      within(front).getByText("Agent active · 24h 6H:30M"),
    ).toBeInTheDocument();
    expect(within(front).queryByText("token 1.5K")).not.toBeInTheDocument();
    expect(within(front).queryByText("token 9,876")).not.toBeInTheDocument();
    expect(
      within(front).getByLabelText(
        "Total Agent working time in the last 24 hours",
      ),
    ).toHaveAttribute(
      "title",
      expect.stringContaining("Total Agent working time in the last 24 hours"),
    );
  });

  it("uses session token usage before run metrics when usage window summary is absent", () => {
    const run = {
      ...TEST_AGENT_WORKSPACE_RUN,
      display: {
        ...TEST_AGENT_WORKSPACE_RUN.display,
        metricsText: {
          ...TEST_AGENT_WORKSPACE_RUN.display?.metricsText,
          tokens: "token 9,876",
        },
      },
    };

    render(
      <WorkspaceTopBar
        run={run}
        theme={workspaceLightTheme}
        sessionTokenUsage={{
          inputTokens: 400,
          outputTokens: 1100,
          totalTokens: 1500,
          messageCount: 2,
          hasUsage: true,
        }}
      />,
    );

    const front = screen.getByLabelText("Top bar run context");
    expect(within(front).getByText("token 1.5K")).toBeInTheDocument();
    expect(within(front).queryByText("token 9,876")).not.toBeInTheDocument();
  });

  it("falls back to run display token metrics and normalizes legacy tok when usage window summary is absent", () => {
    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionTokenUsage={{
          inputTokens: 0,
          outputTokens: 0,
          totalTokens: 0,
          messageCount: 0,
          hasUsage: false,
        }}
      />,
    );

    expect(
      within(screen.getByLabelText("Top bar run context")).getByText(
        "token 1.2k",
      ),
    ).toBeInTheDocument();
  });

  it("shows explicit zero usage and zero agent time for a valid usage window summary", () => {
    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        usageWindowSummary={{
          totalTokens: 0,
          agentWorkingTimeMs: 0,
          windowHours: 24,
        }}
      />,
    );

    const front = screen.getByLabelText("Top bar run context");
    expect(within(front).getByText("token 0")).toBeInTheDocument();
    expect(
      within(front).getByText("Agent active · 24h 0H:00M"),
    ).toBeInTheDocument();
  });

  it("uses custom usage window hours in the agent working time label", () => {
    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        usageWindowSummary={{
          totalTokens: 1000,
          agentWorkingTimeMs: 60_000,
          windowHours: 12,
        }}
      />,
    );

    expect(
      within(screen.getByLabelText("Top bar run context")).getByLabelText(
        "Total Agent working time in the last 12 hours",
      ),
    ).toHaveTextContent("Agent active · 12h 0H:01M");
  });

  it("shows an em dash when no token usage or run token metrics are available", () => {
    const run = {
      ...TEST_AGENT_WORKSPACE_RUN,
      metrics: { ...TEST_AGENT_WORKSPACE_RUN.metrics, tokenCount: 0 },
      display: {
        ...TEST_AGENT_WORKSPACE_RUN.display,
        metricsText: {
          ...TEST_AGENT_WORKSPACE_RUN.display?.metricsText,
          tokens: undefined,
        },
      },
    };

    render(<WorkspaceTopBar run={run} theme={workspaceLightTheme} />);

    expect(
      within(screen.getByLabelText("Top bar run context")).getByText("—"),
    ).toBeInTheDocument();
  });

  it("uses one front scroll container and preserves icons/dividers", () => {
    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        approvalPendingCount={1}
      />,
    );

    const front = screen.getByLabelText("Top bar run context");
    expect(front).toBeInTheDocument();
    expect(within(front).getByText("0.014")).toBeInTheDocument();
    ["Plan", "Retrieve", "Reason", "Tool", "Validate", "Respond"].forEach(
      (label) => expect(within(front).getByText(label)).toBeInTheDocument(),
    );
    expect(within(front).getAllByTestId("topbar-divider")).toHaveLength(2);

    const actions = screen.getByRole("button", { name: "Run prompt" })
      .parentElement as HTMLElement;
    const buttons = within(actions).getAllByRole("button");
    expect(buttons[0]).toHaveAccessibleName("Run prompt");
    expect(buttons[1]).toHaveAccessibleName("Refresh run");
    expect(buttons[2]).toHaveAccessibleName("Toggle scope lock");
    const actionLockIcon = within(buttons[2]).getByTestId("icon-lock");
    expect(actionLockIcon.tagName.toLowerCase()).toBe("svg");
    expect(actionLockIcon.getAttribute("class") ?? "").not.toContain("mr-1.5");

    expect(buttons[3]).toHaveAccessibleName("Stop run");
    expect(
      within(buttons[3]).getByTestId("icon-stop-outline"),
    ).toBeInTheDocument();
    const stopButton = within(actions).getByRole("button", {
      name: "Stop run",
    });
    const approvalsButton = within(actions).getByRole("button", {
      name: "Open approvals, 1 approval pending",
    });
    expect(approvalsButton).toHaveTextContent("1 approval pending");
    const notificationsButton = within(actions).getByRole("button", {
      name: "Open notifications, 3 attention items",
    });
    const shieldIcon = within(approvalsButton).getByTestId("icon-shield");
    expect(shieldIcon.tagName.toLowerCase()).toBe("svg");
    expect(shieldIcon).toHaveAttribute("viewBox", "0 0 24 24");
    expect(shieldIcon).toHaveAttribute("width", "11");
    expect(shieldIcon).toHaveAttribute("height", "11");
    expect(
      shieldIcon.querySelector(
        'path[d="M12 3 4 6v6c0 5 3.5 8.5 8 9 4.5-.5 8-4 8-9V6l-8-3Z"]',
      ),
    ).toBeInTheDocument();
    expect(approvalsButton.firstElementChild).toBe(shieldIcon);
    const actionDividers = within(actions).getAllByTestId("topbar-divider");
    expect(actionDividers).toHaveLength(1);
    const divider = actionDividers[0];
    expect(divider).toHaveStyle({
      backgroundColor: workspaceLightTheme.panelBorder,
    });
    expect(stopButton.nextElementSibling).toBe(divider);
    expect(divider.nextElementSibling).toBe(approvalsButton);

    const bellIcon = within(notificationsButton).getByTestId("icon-bell");
    expect(bellIcon.tagName.toLowerCase()).toBe("svg");
    expect(bellIcon).toHaveAttribute("viewBox", "0 0 24 24");
    expect(bellIcon).toHaveAttribute("width", "14");
    expect(bellIcon).toHaveAttribute("height", "14");
    expect(bellIcon).toHaveAttribute("aria-hidden", "true");
    expect(bellIcon).toHaveClass("h-3.5", "w-3.5", "shrink-0");
    expect(bellIcon).not.toHaveClass("mr-1.5");
    expect(
      bellIcon.querySelector(
        `path[d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2H4.5L6 16Z"]`,
      ),
    ).toBeInTheDocument();
    expect(
      bellIcon.querySelector(`path[d="M10 20a2 2 0 0 0 4 0"]`),
    ).toBeInTheDocument();
    expect(within(notificationsButton).getByText("3")).toBeInTheDocument();
  });

  it("gives icon-only actions stable accessible names", () => {
    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        approvalPendingCount={2}
        notificationAttentionCount={4}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Run prompt" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Refresh run" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Toggle scope lock" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Stop run" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Open approvals, 2 approvals pending",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Open notifications, 4 attention items",
      }),
    ).toBeInTheDocument();
  });

  it("respects disabled states for Refresh, Scope Lock, Approvals, and Notifications", () => {
    const onRefresh = jest.fn();
    const onToggleLock = jest.fn();
    const onOpenApprovals = jest.fn();
    const onOpenNotifications = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onRefresh={onRefresh}
        isRefreshDisabled
        onToggleLock={onToggleLock}
        isScopeLockDisabled
        approvalPendingCount={2}
        onOpenApprovals={onOpenApprovals}
        isApprovalsDisabled
        notificationAttentionCount={4}
        onOpenNotifications={onOpenNotifications}
        isNotificationsDisabled
      />,
    );

    const refreshButton = screen.getByRole("button", { name: "Refresh run" });
    const scopeLockButton = screen.getByRole("button", {
      name: "Toggle scope lock",
    });
    const approvalsButton = screen.getByRole("button", {
      name: "Open approvals, 2 approvals pending",
    });
    const notificationsButton = screen.getByRole("button", {
      name: "Open notifications, 4 attention items",
    });

    expect(refreshButton).toBeDisabled();
    expect(scopeLockButton).toBeDisabled();
    expect(approvalsButton).toBeDisabled();
    expect(notificationsButton).toBeDisabled();

    fireEvent.click(refreshButton);
    fireEvent.click(scopeLockButton);
    fireEvent.click(approvalsButton);
    fireEvent.click(notificationsButton);

    expect(onRefresh).not.toHaveBeenCalled();
    expect(onToggleLock).not.toHaveBeenCalled();
    expect(onOpenApprovals).not.toHaveBeenCalled();
    expect(onOpenNotifications).not.toHaveBeenCalled();
  });

  it("calls onRun when the run button is clicked", () => {
    const onRun = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onRun={onRun}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Run prompt" }));

    expect(onRun).toHaveBeenCalledTimes(1);
  });

  it("calls onStop when the stop button is clicked", () => {
    const onStop = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onStop={onStop}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

    expect(onStop).toHaveBeenCalledTimes(1);
  });

  it("does not call onRun when run is disabled", () => {
    const onRun = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onRun={onRun}
        isRunDisabled
      />,
    );

    const runButton = screen.getByRole("button", { name: "Run prompt" });

    expect(runButton).toBeDisabled();
    fireEvent.click(runButton);
    expect(onRun).not.toHaveBeenCalled();
  });

  it("shows running text and does not call onRun while a prompt is running", () => {
    const onRun = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onRun={onRun}
        isRunningPrompt
      />,
    );

    const runButton = screen.getByRole("button", { name: "Running…" });

    expect(runButton).toBeDisabled();
    fireEvent.click(runButton);
    expect(onRun).not.toHaveBeenCalled();
  });

  it("keeps Run disabled until controlled prompt state allows submission", () => {
    const onRun = jest.fn();
    const { rerender } = render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onRun={onRun}
        isRunDisabled
      />,
    );

    const disabledRunButton = screen.getByRole("button", {
      name: "Run prompt",
    });
    expect(disabledRunButton).toBeDisabled();
    fireEvent.click(disabledRunButton);
    expect(onRun).not.toHaveBeenCalled();

    rerender(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onRun={onRun}
      />,
    );

    const enabledRunButton = screen.getByRole("button", {
      name: "Run prompt",
    });
    expect(enabledRunButton).not.toBeDisabled();
    fireEvent.click(enabledRunButton);
    expect(onRun).toHaveBeenCalledTimes(1);
  });

  it("does not call onStop when stop is disabled", () => {
    const onStop = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onStop={onStop}
        isStopDisabled
      />,
    );

    const stopButton = screen.getByRole("button", { name: "Stop run" });

    expect(stopButton).toBeDisabled();
    fireEvent.click(stopButton);
    expect(onStop).not.toHaveBeenCalled();
  });

  it("marks Stop busy with a loading label while stopping", () => {
    const onStop = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onStop={onStop}
        isStopDisabled
        isStopLoading
      />,
    );

    const stopButton = screen.getByRole("button", { name: "Stopping run…" });

    expect(stopButton).toBeDisabled();
    expect(stopButton).toHaveAttribute("aria-busy", "true");
    fireEvent.click(stopButton);
    expect(onStop).not.toHaveBeenCalled();
  });

  it("keeps Stop disabled for a terminal run when no request is in flight", () => {
    const onStop = jest.fn();
    const terminalRun = {
      ...TEST_AGENT_WORKSPACE_RUN,
      status: "COMPLETED" as const,
      display: {
        ...TEST_AGENT_WORKSPACE_RUN.display,
        statusText: "COMPLETED" as const,
      },
      stages: TEST_AGENT_WORKSPACE_RUN.stages.map((stage) => ({
        ...stage,
        status: "DONE" as const,
      })),
    };

    render(
      <WorkspaceTopBar
        run={terminalRun}
        theme={workspaceLightTheme}
        onStop={onStop}
        isStopDisabled
      />,
    );

    const stopButton = screen.getByRole("button", { name: "Stop run" });

    expect(stopButton).toBeDisabled();
    fireEvent.click(stopButton);
    expect(onStop).not.toHaveBeenCalled();
  });

  it("marks refresh busy and disabled while refreshing", () => {
    const onRefresh = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onRefresh={onRefresh}
        isRefreshing
      />,
    );

    const refreshButton = screen.getByRole("button", {
      name: "Refreshing run…",
    });

    expect(refreshButton).toBeDisabled();
    expect(refreshButton).toHaveAttribute("aria-busy", "true");
    fireEvent.click(refreshButton);
    expect(onRefresh).not.toHaveBeenCalled();
  });

  it("marks scope lock busy and disabled while updating", () => {
    const onToggleLock = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onToggleLock={onToggleLock}
        isScopeLockUpdating
      />,
    );

    const scopeLockButton = screen.getByRole("button", {
      name: "Updating scope lock…",
    });

    expect(scopeLockButton).toBeDisabled();
    expect(scopeLockButton).toHaveAttribute("aria-busy", "true");
    fireEvent.click(scopeLockButton);
    expect(onToggleLock).not.toHaveBeenCalled();
  });

  it("keeps refresh and scope lock disabled when parent marks actions inapplicable", () => {
    const onRefresh = jest.fn();
    const onToggleLock = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onRefresh={onRefresh}
        isRefreshDisabled
        onToggleLock={onToggleLock}
        isScopeLockDisabled
      />,
    );

    const refreshButton = screen.getByRole("button", { name: "Refresh run" });
    const scopeLockButton = screen.getByRole("button", {
      name: "Toggle scope lock",
    });

    expect(refreshButton).toBeDisabled();
    expect(refreshButton).not.toHaveAttribute("aria-busy");
    expect(scopeLockButton).toBeDisabled();
    fireEvent.click(refreshButton);
    fireEvent.click(scopeLockButton);
    expect(onRefresh).not.toHaveBeenCalled();
    expect(onToggleLock).not.toHaveBeenCalled();
  });

  it("calls onOpenApprovals when the approvals action is clicked", () => {
    const onOpenApprovals = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        approvalPendingCount={1}
        onOpenApprovals={onOpenApprovals}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", {
        name: "Open approvals, 1 approval pending",
      }),
    );

    expect(onOpenApprovals).toHaveBeenCalledTimes(1);
  });

  it("keeps approvals disabled when parent marks the action inapplicable", () => {
    const onOpenApprovals = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        approvalPendingCount={1}
        onOpenApprovals={onOpenApprovals}
        isApprovalsDisabled
      />,
    );

    const approvalsButton = screen.getByRole("button", {
      name: "Open approvals, 1 approval pending",
    });

    expect(approvalsButton).toBeDisabled();
    fireEvent.click(approvalsButton);
    expect(onOpenApprovals).not.toHaveBeenCalled();
  });

  it.each([
    [0, "No approvals pending", "Open approvals, 0 approvals pending", true],
    [1, "1 approval pending", "Open approvals, 1 approval pending", false],
    [2, "2 approvals pending", "Open approvals, 2 approvals pending", false],
  ] as const)(
    "renders the approval pending state for %i approval(s)",
    (
      approvalPendingCount,
      expectedApprovalText,
      accessibleName,
      expectedDisabled,
    ) => {
      render(
        <WorkspaceTopBar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceLightTheme}
          approvalPendingCount={approvalPendingCount}
        />,
      );

      const approvalsButton = screen.getByRole("button", {
        name: accessibleName,
      });

      expect(approvalsButton).toHaveTextContent(expectedApprovalText);
      if (expectedDisabled) {
        expect(approvalsButton).toBeDisabled();
        expect(approvalsButton).toHaveStyle({
          backgroundColor: workspaceLightTheme.pillBg,
          borderColor: workspaceLightTheme.pillBorder,
          color: workspaceLightTheme.textSecondary,
        });
      } else {
        expect(approvalsButton).not.toBeDisabled();
        expect(approvalsButton).toHaveStyle({
          backgroundColor: workspaceLightTheme.surfaceWarning,
          borderColor: workspaceLightTheme.warningBorder,
          color: workspaceLightTheme.warning,
        });
      }
    },
  );

  it("keeps notifications disabled when parent marks the action inapplicable", () => {
    const onOpenNotifications = jest.fn();

    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        notificationAttentionCount={2}
        onOpenNotifications={onOpenNotifications}
        isNotificationsDisabled
      />,
    );

    const notificationsButton = screen.getByRole("button", {
      name: "Open notifications, 2 attention items",
    });

    expect(notificationsButton).toBeDisabled();
    expect(within(notificationsButton).getByText("2")).toBeInTheDocument();
    fireEvent.click(notificationsButton);
    expect(onOpenNotifications).not.toHaveBeenCalled();
  });

  it.each([
    [0, "Open notifications, 0 attention items"],
    [3, "Open notifications, 3 attention items"],
  ] as const)(
    "renders notification attention count %i in the accessible label and badge",
    (notificationAttentionCount, accessibleName) => {
      render(
        <WorkspaceTopBar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceLightTheme}
          notificationAttentionCount={notificationAttentionCount}
        />,
      );

      const notificationsButton = screen.getByRole("button", {
        name: accessibleName,
      });

      expect(notificationsButton).toBeInTheDocument();
      expect(
        within(notificationsButton).getByText(
          String(notificationAttentionCount),
        ),
      ).toBeInTheDocument();
      expect(notificationsButton).not.toHaveTextContent("3 unread");
    },
  );

  it("falls back to the legacy display attention count field", () => {
    render(
      <WorkspaceTopBar
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
          display: {
            ...TEST_AGENT_WORKSPACE_RUN.display,
            notificationAttentionCount: undefined,
            unreadNotificationsCount: 5,
          },
        }}
        theme={workspaceLightTheme}
      />,
    );

    const notificationsButton = screen.getByRole("button", {
      name: "Open notifications, 5 attention items",
    });

    expect(within(notificationsButton).getByText("5")).toBeInTheDocument();
  });

  it.each([
    ["light", workspaceLightTheme],
    ["dark", workspaceDarkTheme],
  ])(
    "uses adaptive theme colors for trailing action buttons in %s mode",
    (_mode, theme) => {
      render(<WorkspaceTopBar run={TEST_AGENT_WORKSPACE_RUN} theme={theme} />);

      const stopButton = screen.getByRole("button", { name: "Stop run" });
      expect(stopButton).toHaveStyle({
        backgroundColor: theme.surfaceError,
        borderColor: theme.surfaceErrorBorder,
        color: theme.error,
      });
      expect(stopButton).not.toHaveStyle({ backgroundColor: "#ffe4e6" });
      expect(stopButton).not.toHaveStyle({ color: "#be123c" });

      const notificationsButton = screen.getByRole("button", {
        name: "Open notifications, 3 attention items",
      });
      expect(notificationsButton).toHaveStyle({
        backgroundColor: theme.pillBg,
        borderColor: theme.pillBorder,
        color: theme.textSecondary,
      });
      expect(notificationsButton).not.toHaveStyle({
        backgroundColor: "#ffffff",
      });

      const notificationBadge = within(notificationsButton).getByText("3");
      expect(notificationBadge).toBeInTheDocument();
      expect(notificationBadge).toHaveStyle({
        backgroundColor: "#ef4444",
        color: "#ffffff",
      });
    },
  );

  it("does not hardcode the trailing action light-mode colors in WorkspaceTopBar", () => {
    const source = readFileSync(join(__dirname, "WorkspaceTopBar.tsx"), "utf8");

    expect(source).not.toContain('backgroundColor: "#ffe4e6"');
    expect(source).not.toContain('borderColor: "#fecdd3"');
    expect(source).not.toContain('color: "#be123c"');
    expect(source).not.toContain('backgroundColor: "#ffffff"');
    expect(source).not.toContain("1 approval pending");
    expect(source).not.toContain("3 unread");
    expect(source).not.toContain(" unread");
  });
});
