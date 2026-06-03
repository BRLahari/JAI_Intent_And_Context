import { fireEvent, render, screen, within } from "@testing-library/react";
import { RunSidebar } from "../components/RunSidebar";
import { MOCK_AGENT_WORKSPACE_RUN, MOCK_RUN_GROUPS } from "../constants";
import { workspaceLightTheme } from "../theme";

jest.mock("@/components/jai/JaiLogo", () => ({
  JaiLogo: ({ className = "" }: { className?: string }) => (
    <div data-testid="sidebar-logo" className={className}>
      JAI Logo
    </div>
  ),
}));

describe("RunSidebar", () => {
  it("renders full-row logo size and full-width new run button", () => {
    render(
      <RunSidebar run={MOCK_AGENT_WORKSPACE_RUN} theme={workspaceLightTheme} />,
    );
    expect(screen.getByTestId("sidebar-logo")).toHaveClass("h-11", "w-full");
    expect(screen.getByRole("button", { name: "Create new run" })).toHaveClass(
      "w-full",
    );
    const filters = screen.getByTestId("run-sidebar-filters");
    expect(within(filters).getAllByRole("tab")).toHaveLength(4);
  });

  it("search input and filter behavior remain functional", () => {
    render(
      <RunSidebar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        runGroups={MOCK_RUN_GROUPS}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));
    expect(screen.getByText("Customer escalation #4821")).toBeInTheDocument();
    const input = screen.getByRole("textbox", { name: "Search runs, agents" });
    fireEvent.change(input, { target: { value: "invoice" } });
    expect(
      screen.queryByText("Customer escalation #4821"),
    ).not.toBeInTheDocument();
  });

  it("selects local sessions without invoking run selection when no run is bound", () => {
    const onSelectSession = jest.fn();
    const onSelectRun = jest.fn();

    render(
      <RunSidebar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "local-session-1",
                title: "Local shell",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isLocalShell: true,
              },
            ],
          },
        ]}
        selectedSessionId="local-session-1"
        onSelectSession={onSelectSession}
        onSelectRun={onSelectRun}
      />,
    );

    const session = screen.getByRole("button", { name: /Local shell/i });
    expect(session).toHaveAttribute("aria-current", "true");
    expect(session).not.toHaveAttribute("data-run-id");

    fireEvent.click(session);

    expect(onSelectSession).toHaveBeenCalledWith("local-session-1");
    expect(onSelectRun).not.toHaveBeenCalled();
  });

  it("keeps run selection compatibility for bound sessions", () => {
    const onSelectSession = jest.fn();
    const onSelectRun = jest.fn();

    render(
      <RunSidebar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "session-1",
                runId: "run-1",
                title: "Bound session",
                agentName: "finance_agent",
                status: "RUNNING",
                timeLabel: "2m",
              },
            ],
          },
        ]}
        selectedSessionId="session-1"
        onSelectSession={onSelectSession}
        onSelectRun={onSelectRun}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Bound session/i }));

    expect(onSelectSession).toHaveBeenCalledWith("session-1");
    expect(onSelectRun).toHaveBeenCalledWith("run-1");
  });
});
