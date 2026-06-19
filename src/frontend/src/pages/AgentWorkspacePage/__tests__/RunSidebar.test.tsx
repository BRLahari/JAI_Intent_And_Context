import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import React from "react";
import {
  TEST_AGENT_WORKSPACE_RUN,
  TEST_RUN_GROUPS,
} from "../__fixtures__/agentWorkspaceRunFixtures";
import { RunSidebar } from "../components/RunSidebar";
import { workspaceLightTheme } from "../theme";

jest.mock("@/components/jai/JaiLogo", () => ({
  JaiLogo: ({ className = "" }: { className?: string }) => (
    <div data-testid="sidebar-logo" className={className}>
      JAI Logo
    </div>
  ),
}));

const mockNavigatorPlatform = (platform: string) => {
  const originalDescriptor = Object.getOwnPropertyDescriptor(
    window.navigator,
    "platform",
  );

  Object.defineProperty(window.navigator, "platform", {
    configurable: true,
    value: platform,
  });

  return () => {
    if (originalDescriptor) {
      Object.defineProperty(window.navigator, "platform", originalDescriptor);
      return;
    }

    delete (window.navigator as unknown as { platform?: string }).platform;
  };
};

jest.mock("@/customization/components/custom-AccountMenu", () => {
  const React = require("react");

  function MockCustomAccountMenu({
    showUsername = false,
  }: {
    showUsername?: boolean;
  }) {
    const [open, setOpen] = React.useState(false);

    return (
      <div>
        <button
          data-testid="user_menu_button"
          onClick={() => setOpen((current: boolean) => !current)}
          type="button"
        >
          <span data-testid="user-profile-settings">Profile</span>
          {showUsername ? <span>workspace-user</span> : null}
        </button>
        {open ? (
          <button data-testid="menu_settings_button" type="button">
            Settings
          </button>
        ) : null}
      </div>
    );
  }

  return {
    __esModule: true,
    CustomAccountMenu: MockCustomAccountMenu,
    default: MockCustomAccountMenu,
  };
});

describe("RunSidebar", () => {
  it("renders full-row logo size and full-width new run button", () => {
    render(
      <RunSidebar run={TEST_AGENT_WORKSPACE_RUN} theme={workspaceLightTheme} />,
    );
    expect(screen.getByTestId("sidebar-logo")).toHaveClass("h-11", "w-full");
    expect(screen.getByRole("button", { name: "Create new run" })).toHaveClass(
      "w-full",
    );
    const filters = screen.getByTestId("run-sidebar-filters");
    expect(within(filters).getAllByRole("tab")).toHaveLength(4);
  });

  it("renders no production fallback mock rows when groups are omitted", () => {
    render(
      <RunSidebar run={TEST_AGENT_WORKSPACE_RUN} theme={workspaceLightTheme} />,
    );

    expect(screen.getByText("No runs yet")).toBeInTheDocument();
    expect(screen.queryByText("Q3 revenue analysis")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Customer escalation #4821"),
    ).not.toBeInTheDocument();
  });

  it("uses the shared account menu instead of hard-coded identity text", () => {
    render(
      <RunSidebar run={TEST_AGENT_WORKSPACE_RUN} theme={workspaceLightTheme} />,
    );

    expect(screen.queryByText("Priya Menon")).not.toBeInTheDocument();
    expect(screen.queryByText("acme · analyst")).not.toBeInTheDocument();
    expect(screen.getByTestId("user_menu_button")).toBeInTheDocument();
    expect(screen.getByTestId("user-profile-settings")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("user_menu_button"));

    expect(screen.getByTestId("menu_settings_button")).toBeInTheDocument();
  });

  it("shows the macOS preferred shortcut hint", () => {
    const restorePlatform = mockNavigatorPlatform("MacIntel");

    try {
      render(
        <RunSidebar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceLightTheme}
        />,
      );

      expect(screen.getByText("⌘K")).toBeInTheDocument();
      expect(screen.queryByText("Ctrl+K")).not.toBeInTheDocument();
    } finally {
      restorePlatform();
    }
  });

  it("shows the non-macOS preferred shortcut hint", () => {
    const restorePlatform = mockNavigatorPlatform("Win32");

    try {
      render(
        <RunSidebar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceLightTheme}
        />,
      );

      const shortcutBadge = screen.getByText("Ctrl+K");
      expect(shortcutBadge).toBeInTheDocument();
      expect(shortcutBadge).toHaveClass("whitespace-nowrap", "shrink-0");
      expect(screen.queryByText("⌘K")).not.toBeInTheDocument();
    } finally {
      restorePlatform();
    }
  });

  it("passes showUsername mode to the sidebar account menu", () => {
    render(
      <RunSidebar run={TEST_AGENT_WORKSPACE_RUN} theme={workspaceLightTheme} />,
    );

    expect(screen.getByText("workspace-user")).toBeInTheDocument();
  });

  it("exposes rename and clear actions for Default Session", async () => {
    const onRenameSession = jest.fn();
    const onDeleteSession = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "default-session",
                title: "Default Session",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isDefault: true,
                isLocalShell: true,
              },
            ],
          },
        ]}
        selectedSessionId="default-session"
        onRenameSession={onRenameSession}
        onDeleteSession={onDeleteSession}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Rename session Default Session / }),
    );
    fireEvent.change(screen.getByTestId("workspace-session-rename-input"), {
      target: { value: "Renamed default" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Save session Default Session / }),
    );

    await waitFor(() =>
      expect(onRenameSession).toHaveBeenCalledWith(
        "default-session",
        "Renamed default",
      ),
    );

    fireEvent.click(
      await screen.findByRole("button", { name: /Clear default session / }),
    );
    expect(onDeleteSession).toHaveBeenCalledWith("default-session");
  });

  it("omits missing agent names from session metadata", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "session-missing-agent",
                title: "Untitled agent",
                agentName: "—",
                status: "PENDING",
                timeLabel: "9h",
              },
            ],
          },
        ]}
      />,
    );

    expect(screen.getByText("9h")).toBeInTheDocument();
    expect(screen.queryByText("— · 9h")).not.toBeInTheDocument();
  });

  it("forwards searchInputRef to the actual search input", () => {
    const searchInputRef = React.createRef<HTMLInputElement>();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        searchInputRef={searchInputRef}
      />,
    );

    expect(searchInputRef.current).toBe(
      screen.getByRole("textbox", { name: "Search runs, agents" }),
    );
  });

  it("does not register a window keydown shortcut listener", () => {
    const addEventListenerSpy = jest.spyOn(window, "addEventListener");

    try {
      render(
        <RunSidebar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceLightTheme}
        />,
      );

      expect(
        addEventListenerSpy.mock.calls.some(
          ([eventName]) => eventName === "keydown",
        ),
      ).toBe(false);
    } finally {
      addEventListenerSpy.mockRestore();
    }
  });

  it("search input and filter behavior remain functional", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        runGroups={TEST_RUN_GROUPS}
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

  it("filters local-only session groups by search and status without parent handlers", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "running-session",
                title: "Revenue analysis",
                agentName: "revenue_agent",
                status: "RUNNING",
                runId: "run-running-session",
                timeLabel: "now",
              },
              {
                id: "pending-session",
                title: "Invoice review",
                agentName: "invoice_agent",
                status: "PENDING",
                runId: "run-pending-session",
                timeLabel: "1m",
              },
              {
                id: "blocked-session",
                title: "Compliance approval",
                agentName: "compliance_agent",
                status: "BLOCKED",
                runId: "run-blocked-session",
                timeLabel: "2m",
              },
              {
                id: "failed-session",
                title: "Customer escalation",
                agentName: "support_agent",
                status: "FAILED",
                runId: "run-failed-session",
                timeLabel: "3m",
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Active" }));
    expect(screen.getByText("Revenue analysis")).toBeInTheDocument();
    expect(screen.queryByText("Invoice review")).not.toBeInTheDocument();
    expect(screen.queryByText("Compliance approval")).not.toBeInTheDocument();
    expect(screen.queryByText("Customer escalation")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Pending" }));
    expect(screen.queryByText("Revenue analysis")).not.toBeInTheDocument();
    expect(screen.getByText("Invoice review")).toBeInTheDocument();
    expect(screen.getByText("Compliance approval")).toBeInTheDocument();
    expect(screen.queryByText("Customer escalation")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));
    expect(screen.queryByText("Revenue analysis")).not.toBeInTheDocument();
    expect(screen.queryByText("Invoice review")).not.toBeInTheDocument();
    expect(screen.queryByText("Compliance approval")).not.toBeInTheDocument();
    expect(screen.getByText("Customer escalation")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "All" }));
    expect(screen.getByText("Revenue analysis")).toBeInTheDocument();
    expect(screen.getByText("Invoice review")).toBeInTheDocument();
    expect(screen.getByText("Compliance approval")).toBeInTheDocument();
    expect(screen.getByText("Customer escalation")).toBeInTheDocument();

    fireEvent.change(
      screen.getByRole("textbox", { name: "Search runs, agents" }),
      { target: { value: "invoice" } },
    );
    expect(screen.queryByText("Revenue analysis")).not.toBeInTheDocument();
    expect(screen.getByText("Invoice review")).toBeInTheDocument();
    expect(screen.queryByText("Compliance approval")).not.toBeInTheDocument();
    expect(screen.queryByText("Customer escalation")).not.toBeInTheDocument();
  });

  it("shows a clear empty filter state without falling back to unfiltered sessions", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "running-session",
                title: "Revenue analysis",
                agentName: "revenue_agent",
                status: "RUNNING",
                runId: "run-running-session",
                timeLabel: "now",
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

    expect(
      screen.getByText("No sessions match the current search or filter."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Revenue analysis")).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-session-item"),
    ).not.toBeInTheDocument();
  });

  it("shows a clear empty filter state without falling back to unfiltered runs", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        runGroups={TEST_RUN_GROUPS}
      />,
    );

    fireEvent.change(
      screen.getByRole("textbox", { name: "Search runs, agents" }),
      { target: { value: "missing" } },
    );

    expect(
      screen.getByText("No runs match the current search or filter."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Q3 revenue analysis")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Customer escalation #4821"),
    ).not.toBeInTheDocument();
  });

  it("does not show Default Session for externally filtered no-match search results", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[]}
        forceNoMatchingSessions
        useExternalSessionFiltering
      />,
    );

    expect(
      screen.getByText("No sessions match the current search or filter."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Default Session")).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-session-item"),
    ).not.toBeInTheDocument();
  });

  it("shows only FAILED sessions when the Failed filter is active", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "failed-session",
                title: "Failed session",
                agentName: "support_agent",
                status: "FAILED",
                runId: "run-failed-session",
                timeLabel: "3m",
              },
              {
                id: "running-session",
                title: "Running session",
                agentName: "revenue_agent",
                status: "RUNNING",
                runId: "run-running-session",
                timeLabel: "now",
              },
              {
                id: "pending-session",
                title: "Pending session",
                agentName: "invoice_agent",
                status: "PENDING",
                runId: "run-pending-session",
                timeLabel: "1m",
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

    expect(screen.getByText("Failed session")).toBeInTheDocument();
    expect(screen.queryByText("Running session")).not.toBeInTheDocument();
    expect(screen.queryByText("Pending session")).not.toBeInTheDocument();
  });

  it("shows only PENDING and BLOCKED sessions when the Pending filter is active", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "pending-session",
                title: "Pending session",
                agentName: "invoice_agent",
                status: "PENDING",
                runId: "run-pending-session",
                timeLabel: "1m",
              },
              {
                id: "blocked-session",
                title: "Blocked session",
                agentName: "compliance_agent",
                status: "BLOCKED",
                runId: "run-blocked-session",
                timeLabel: "2m",
              },
              {
                id: "running-session",
                title: "Running session",
                agentName: "revenue_agent",
                status: "RUNNING",
                runId: "run-running-session",
                timeLabel: "now",
              },
              {
                id: "failed-session",
                title: "Failed session",
                agentName: "support_agent",
                status: "FAILED",
                runId: "run-failed-session",
                timeLabel: "3m",
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Pending" }));

    expect(screen.getByText("Pending session")).toBeInTheDocument();
    expect(screen.getByText("Blocked session")).toBeInTheDocument();
    expect(screen.queryByText("Running session")).not.toBeInTheDocument();
    expect(screen.queryByText("Failed session")).not.toBeInTheDocument();
  });

  it("hides Default Session from Pending until it has a persisted pending run", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "default-session",
                title: "Default Session",
                agentName: "Revenue agent",
                status: "PENDING",
                timeLabel: "now",
                isDefault: true,
                isLocalShell: true,
              },
              {
                id: "persisted-pending-session",
                title: "Persisted pending session",
                agentName: "invoice_agent",
                status: "PENDING",
                runId: "run-persisted-pending-session",
                timeLabel: "1m",
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Pending" }));

    const sessionItems = screen.getAllByTestId("workspace-session-item");
    expect(sessionItems).toHaveLength(1);
    expect(sessionItems[0]).toHaveTextContent("Persisted pending session");
    expect(screen.queryByText("Default Session")).not.toBeInTheDocument();
  });

  it("applies session search and status filters as an intersection", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "pending-invoice-session",
                title: "Invoice approval",
                agentName: "invoice_agent",
                status: "PENDING",
                runId: "run-pending-invoice-session",
                timeLabel: "1m",
              },
              {
                id: "pending-revenue-session",
                title: "Revenue approval",
                agentName: "revenue_agent",
                status: "PENDING",
                runId: "run-pending-revenue-session",
                timeLabel: "2m",
              },
              {
                id: "failed-invoice-session",
                title: "Invoice failure",
                agentName: "invoice_agent",
                status: "FAILED",
                runId: "run-failed-invoice-session",
                timeLabel: "3m",
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Pending" }));
    fireEvent.change(
      screen.getByRole("textbox", { name: "Search runs, agents" }),
      { target: { value: "invoice" } },
    );

    const sessionItems = screen.getAllByTestId("workspace-session-item");
    expect(sessionItems).toHaveLength(1);
    expect(sessionItems[0]).toHaveTextContent("Invoice approval");
    expect(screen.queryByText("Revenue approval")).not.toBeInTheDocument();
    expect(screen.queryByText("Invoice failure")).not.toBeInTheDocument();
  });

  it("restores Default Session first when the All filter is active", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "running-session",
                title: "Running session",
                agentName: "revenue_agent",
                status: "RUNNING",
                runId: "run-running-session",
                timeLabel: "now",
              },
              {
                id: "default-session",
                title: "Default Session",
                agentName: "Revenue agent",
                status: "PENDING",
                timeLabel: "now",
                isDefault: true,
              },
              {
                id: "failed-session",
                title: "Failed session",
                agentName: "support_agent",
                status: "FAILED",
                runId: "run-failed-session",
                timeLabel: "3m",
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));
    expect(screen.getByText("Failed session")).toBeInTheDocument();
    expect(screen.queryByText("Default Session")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "All" }));

    const sessionItems = screen.getAllByTestId("workspace-session-item");
    expect(sessionItems[0]).toHaveTextContent("Default Session");
    expect(sessionItems[1]).toHaveTextContent("Running session");
    expect(sessionItems[2]).toHaveTextContent("Failed session");
  });

  it("shows Load more for paginated session groups and calls the load callback", () => {
    const onLoadMoreSessions = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "shared-session-1",
                title: "Shared session one",
                agentName: "revenue_agent",
                status: "RUNNING",
                timeLabel: "now",
              },
            ],
          },
        ]}
        hasMoreSessions
        onLoadMoreSessions={onLoadMoreSessions}
      />,
    );

    const loadMoreButton = screen.getByRole("button", { name: "Load more" });
    expect(loadMoreButton).toBeInTheDocument();

    fireEvent.click(loadMoreButton);

    expect(onLoadMoreSessions).toHaveBeenCalledTimes(1);
  });

  it("disables Load more while additional sessions are loading", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "shared-session-1",
                title: "Shared session one",
                agentName: "revenue_agent",
                status: "RUNNING",
                timeLabel: "now",
              },
            ],
          },
        ]}
        hasMoreSessions
        isLoadingMoreSessions
        onLoadMoreSessions={jest.fn()}
      />,
    );

    const loadMoreButton = screen.getByRole("button", {
      name: "Loading more...",
    });
    expect(loadMoreButton).toBeDisabled();
  });

  it("selects local sessions without invoking run selection when no run is bound", () => {
    const onSelectSession = jest.fn();
    const onSelectRun = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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

    const session = screen.getByTestId("workspace-session-item");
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
        run={TEST_AGENT_WORKSPACE_RUN}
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

    fireEvent.click(screen.getByTestId("workspace-session-item"));

    expect(onSelectSession).toHaveBeenCalledWith("session-1");
    expect(onSelectRun).toHaveBeenCalledWith("run-1");
  });

  it("uses row discriminators so duplicate session titles can be renamed independently", async () => {
    function Harness() {
      const [sessions, setSessions] = React.useState([
        {
          id: "local-session-11111111",
          title: "New run",
          agentName: "finance_agent",
          status: "PENDING" as const,
          timeLabel: "now",
          isLocalShell: true,
        },
        {
          id: "local-session-22222222",
          title: "New run",
          agentName: "finance_agent",
          status: "PENDING" as const,
          timeLabel: "now",
          isLocalShell: true,
        },
      ]);

      return (
        <RunSidebar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceLightTheme}
          sessionGroups={[{ label: "TODAY", sessions }]}
          selectedSessionId="local-session-11111111"
          onRenameSession={(sessionId, nextTitle) =>
            setSessions((currentSessions) =>
              currentSessions.map((session) =>
                session.id === sessionId
                  ? { ...session, title: nextTitle }
                  : session,
              ),
            )
          }
        />
      );
    }

    render(<Harness />);

    expect(
      screen.getByRole("button", { name: "Rename session New run 11111111" }),
    ).toHaveAttribute("data-session-id", "local-session-11111111");
    const secondRenameButton = screen.getByRole("button", {
      name: "Rename session New run 22222222",
    });
    expect(secondRenameButton).toHaveAttribute(
      "data-session-id",
      "local-session-22222222",
    );

    fireEvent.click(secondRenameButton);
    fireEvent.change(screen.getByTestId("workspace-session-rename-input"), {
      target: { value: "Renamed second run" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Save session New run 22222222" }),
    );

    expect(await screen.findByText("Renamed second run")).toBeInTheDocument();
    expect(screen.getByText("New run")).toBeInTheDocument();
    expect(screen.queryByText("Renamed first run")).not.toBeInTheDocument();
  });

  it("renames non-default sessions through the callback and reflects parent state", async () => {
    function Harness() {
      const [title, setTitle] = React.useState("Local shell");

      return (
        <RunSidebar
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceLightTheme}
          sessionGroups={[
            {
              label: "TODAY",
              sessions: [
                {
                  id: "local-session-1",
                  title,
                  agentName: "finance_agent",
                  status: "PENDING",
                  timeLabel: "now",
                  isLocalShell: true,
                },
              ],
            },
          ]}
          selectedSessionId="local-session-1"
          onRenameSession={(_, nextTitle) => setTitle(nextTitle)}
        />
      );
    }

    render(<Harness />);

    fireEvent.click(
      screen.getByRole("button", { name: /Rename session Local shell / }),
    );
    fireEvent.change(screen.getByRole("textbox", { name: /Session title/i }), {
      target: { value: "Renamed local shell" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Save session Local shell / }),
    );

    expect(await screen.findByText("Renamed local shell")).toBeInTheDocument();
  });

  it("selects the full rename input value after entering rename mode", () => {
    const originalRequestAnimationFrame = window.requestAnimationFrame;
    const originalCancelAnimationFrame = window.cancelAnimationFrame;

    window.requestAnimationFrame = (callback: FrameRequestCallback) => {
      callback(0);
      return 1;
    };
    window.cancelAnimationFrame = jest.fn();

    try {
      render(
        <RunSidebar
          run={TEST_AGENT_WORKSPACE_RUN}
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
          onRenameSession={jest.fn()}
        />,
      );

      fireEvent.click(
        screen.getByRole("button", { name: /Rename session Local shell / }),
      );

      const input = screen.getByTestId(
        "workspace-session-rename-input",
      ) as HTMLInputElement;

      expect(input).toHaveFocus();
      expect(input.selectionStart).toBe(0);
      expect(input.selectionEnd).toBe("Local shell".length);
    } finally {
      window.requestAnimationFrame = originalRequestAnimationFrame;
      window.cancelAnimationFrame = originalCancelAnimationFrame;
    }
  });

  it("calls select once after rename starts", () => {
    const originalRequestAnimationFrame = window.requestAnimationFrame;
    const originalCancelAnimationFrame = window.cancelAnimationFrame;
    const selectSpy = jest.spyOn(HTMLInputElement.prototype, "select");

    window.requestAnimationFrame = (callback: FrameRequestCallback) => {
      callback(0);
      return 1;
    };
    window.cancelAnimationFrame = jest.fn();

    try {
      render(
        <RunSidebar
          run={TEST_AGENT_WORKSPACE_RUN}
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
          onRenameSession={jest.fn()}
        />,
      );

      fireEvent.click(
        screen.getByRole("button", { name: /Rename session Local shell / }),
      );

      expect(selectSpy).toHaveBeenCalledTimes(1);
    } finally {
      selectSpy.mockRestore();
      window.requestAnimationFrame = originalRequestAnimationFrame;
      window.cancelAnimationFrame = originalCancelAnimationFrame;
    }
  });

  it("does not select all text again when typing multiple characters", () => {
    const originalRequestAnimationFrame = window.requestAnimationFrame;
    const originalCancelAnimationFrame = window.cancelAnimationFrame;
    const selectSpy = jest.spyOn(HTMLInputElement.prototype, "select");

    window.requestAnimationFrame = (callback: FrameRequestCallback) => {
      callback(0);
      return 1;
    };
    window.cancelAnimationFrame = jest.fn();

    try {
      render(
        <RunSidebar
          run={TEST_AGENT_WORKSPACE_RUN}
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
          onRenameSession={jest.fn()}
        />,
      );

      fireEvent.click(
        screen.getByRole("button", { name: /Rename session Local shell / }),
      );

      const input = screen.getByTestId(
        "workspace-session-rename-input",
      ) as HTMLInputElement;

      fireEvent.change(input, { target: { value: "Local shell a" } });
      input.setSelectionRange(input.value.length, input.value.length);
      fireEvent.change(input, { target: { value: "Local shell ab" } });

      expect(selectSpy).toHaveBeenCalledTimes(1);
      expect(input.selectionStart).toBe(input.value.length);
      expect(input.selectionEnd).toBe(input.value.length);
    } finally {
      selectSpy.mockRestore();
      window.requestAnimationFrame = originalRequestAnimationFrame;
      window.cancelAnimationFrame = originalCancelAnimationFrame;
    }
  });

  it("preserves draft text when session groups refresh while editing", () => {
    const { rerender } = render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        onRenameSession={jest.fn()}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Rename session Local shell / }),
    );
    fireEvent.change(screen.getByTestId("workspace-session-rename-input"), {
      target: { value: "Local draft title" },
    });

    rerender(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "local-session-1",
                title: "Server refreshed title",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isLocalShell: true,
              },
            ],
          },
        ]}
        selectedSessionId="local-session-1"
        onRenameSession={jest.fn()}
      />,
    );

    expect(screen.getByTestId("workspace-session-rename-input")).toHaveValue(
      "Local draft title",
    );
    expect(
      screen.queryByText("Server refreshed title"),
    ).not.toBeInTheDocument();
  });

  it("saves the trimmed draft title for the renamed session", async () => {
    const onRenameSession = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        onRenameSession={onRenameSession}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Rename session Local shell / }),
    );
    fireEvent.change(screen.getByTestId("workspace-session-rename-input"), {
      target: { value: "  Trimmed title  " },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Save session Local shell / }),
    );

    expect(onRenameSession).toHaveBeenCalledWith(
      "local-session-1",
      "Trimmed title",
    );
    await waitFor(() =>
      expect(screen.queryByTestId("workspace-session-rename-input")).toBeNull(),
    );
  });

  it("restores the previous rendered title when rename is cancelled", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        onRenameSession={jest.fn()}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Rename session Local shell / }),
    );
    fireEvent.change(screen.getByTestId("workspace-session-rename-input"), {
      target: { value: "Discarded draft" },
    });
    fireEvent.click(
      screen.getByRole("button", {
        name: /Cancel rename session Local shell /,
      }),
    );

    expect(screen.getByText("Local shell")).toBeInTheDocument();
    expect(screen.queryByText("Discarded draft")).not.toBeInTheDocument();
    expect(screen.queryByTestId("workspace-session-rename-input")).toBeNull();
  });

  it("autofocuses the rename input and saves keyboard edits with Enter", async () => {
    const onRenameSession = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        onRenameSession={onRenameSession}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Rename session Local shell / }),
    );

    const input = screen.getByTestId("workspace-session-rename-input");
    expect(input).toHaveFocus();

    fireEvent.input(input, { target: { value: "Typed title" } });
    fireEvent.keyDown(input, { key: "Enter" });

    expect(onRenameSession).toHaveBeenCalledWith(
      "local-session-1",
      "Typed title",
    );
    await waitFor(() =>
      expect(screen.queryByTestId("workspace-session-rename-input")).toBeNull(),
    );
  });

  it("cancels keyboard rename edits with Escape", () => {
    const onRenameSession = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        onRenameSession={onRenameSession}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Rename session Local shell / }),
    );

    const input = screen.getByTestId("workspace-session-rename-input");
    fireEvent.input(input, { target: { value: "Discarded title" } });
    fireEvent.keyDown(input, { key: "Escape" });

    expect(onRenameSession).not.toHaveBeenCalled();
    expect(screen.getByText("Local shell")).toBeInTheDocument();
    expect(screen.queryByTestId("workspace-session-rename-input")).toBeNull();
  });

  it("exposes rename and clear for the default session", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "default-workspace-session",
                title: "Default Session",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isLocalShell: true,
                isDefault: true,
              },
            ],
          },
        ]}
        selectedSessionId="default-workspace-session"
      />,
    );

    expect(
      screen.getByRole("button", { name: /Rename session Default Session / }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Clear default session / }),
    ).toBeInTheDocument();
  });

  it("keeps the old title visible when a parent-owned rename fails", async () => {
    const onRenameSession = jest.fn(async () => {
      throw new Error("Rename failed");
    });

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        onRenameSession={onRenameSession}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Rename session Local shell / }),
    );
    fireEvent.change(screen.getByRole("textbox", { name: /Session title/i }), {
      target: { value: "Failed title" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Save session Local shell / }),
    );

    expect(onRenameSession).toHaveBeenCalledWith(
      "local-session-1",
      "Failed title",
    );
    expect(await screen.findByText("Local shell")).toBeInTheDocument();
    expect(screen.queryByText("Failed title")).not.toBeInTheDocument();
  });

  it("routes non-default session deletes through the callback", () => {
    const onDeleteSession = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        onDeleteSession={onDeleteSession}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Delete session Local shell / }),
    );

    expect(onDeleteSession).toHaveBeenCalledWith("local-session-1");
  });

  it("renders a load more button after sessions and invokes the callback", () => {
    const onLoadMoreSessions = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        hasMoreSessions
        onLoadMoreSessions={onLoadMoreSessions}
      />,
    );

    const sessionList = screen.getByRole("list");
    const loadMoreButton = screen.getByRole("button", { name: "Load more" });

    expect(loadMoreButton).toBeVisible();
    expect(sessionList.compareDocumentPosition(loadMoreButton)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );

    fireEvent.click(loadMoreButton);

    expect(onLoadMoreSessions).toHaveBeenCalledTimes(1);
  });

  it("disables load more while more sessions are loading", () => {
    const onLoadMoreSessions = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        hasMoreSessions
        isLoadingMoreSessions
        onLoadMoreSessions={onLoadMoreSessions}
      />,
    );

    const loadMoreButton = screen.getByRole("button", {
      name: "Loading more...",
    });

    expect(loadMoreButton).toBeDisabled();
    expect(loadMoreButton).toBeVisible();

    fireEvent.click(loadMoreButton);

    expect(onLoadMoreSessions).not.toHaveBeenCalled();
  });

  it("does not render load more when there are no additional sessions", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
      />,
    );

    expect(
      screen.queryByRole("button", { name: "Load more" }),
    ).not.toBeInTheDocument();
  });

  it("shows compact loading state for workspace sessions", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[]}
        isLoadingSessions
      />,
    );

    expect(screen.getByText("Loading sessions...")).toBeInTheDocument();
  });

  it("shows compact session error with retry when persistence is available", () => {
    const onRetrySessions = jest.fn();

    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[]}
        sessionsError="Request failed"
        onRetrySessions={onRetrySessions}
      />,
    );

    expect(screen.getByText("Could not load sessions")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(onRetrySessions).toHaveBeenCalledTimes(1);
  });

  it("suppresses session error copy and prompts sign-in in local-only mode", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[]}
        sessionsError="Unable to load"
        isLocalOnly
      />,
    );

    expect(
      screen.queryByText("Could not load sessions"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(/Sign in to persist workspace runs/),
    ).toBeInTheDocument();
  });

  it("shows no matching sessions when search filters out all session rows", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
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
      />,
    );

    fireEvent.change(
      screen.getByRole("textbox", { name: "Search runs, agents" }),
      {
        target: { value: "missing" },
      },
    );

    expect(
      screen.getByText("No sessions match the current search or filter."),
    ).toBeInTheDocument();
  });

  it("hides Default Session when local failed filter excludes its pending status", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "default-workspace-session",
                title: "Default Session",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isLocalShell: true,
                isDefault: true,
              },
              {
                id: "running-workspace-session",
                title: "Running workspace session",
                agentName: "ops_agent",
                status: "RUNNING",
                runId: "run-running-workspace-session",
                timeLabel: "now",
                isLocalShell: false,
              },
              {
                id: "failed-workspace-session",
                title: "Failed workspace session",
                agentName: "ops_agent",
                status: "FAILED",
                runId: "run-failed-workspace-session",
                timeLabel: "1m ago",
                isLocalShell: false,
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

    const sessionItems = screen.getAllByTestId("workspace-session-item");
    expect(sessionItems).toHaveLength(1);
    expect(sessionItems[0]).toHaveTextContent("Failed workspace session");
    expect(screen.queryByText("Default Session")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Running workspace session"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("No sessions match the current search or filter."),
    ).not.toBeInTheDocument();
  });

  it("shows no matching sessions when search does not match the Default Session", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "default-workspace-session",
                title: "Default Session",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isLocalShell: true,
                isDefault: true,
              },
            ],
          },
        ]}
      />,
    );

    fireEvent.change(
      screen.getByRole("textbox", { name: "Search runs, agents" }),
      {
        target: { value: "invoice" },
      },
    );

    expect(
      screen.getByText("No sessions match the current search or filter."),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-session-item"),
    ).not.toBeInTheDocument();
  });

  it("keeps Default Session visible and adds an empty note when it is the only session", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "default-workspace-session",
                title: "Default Session",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isLocalShell: true,
                isDefault: true,
              },
            ],
          },
        ]}
        selectedSessionId="default-workspace-session"
      />,
    );

    expect(screen.getByTestId("workspace-session-item")).toHaveTextContent(
      "Default Session",
    );
    expect(screen.getByText("Start a run to see it here.")).toBeInTheDocument();
  });
  it("keeps the default session visible while loading shared sessions", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "default-workspace-session",
                title: "Default Session",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isLocalShell: true,
                isDefault: true,
              },
            ],
          },
        ]}
        selectedSessionId="default-workspace-session"
        isLoadingSessions
      />,
    );

    expect(screen.getByText("Loading sessions...")).toBeInTheDocument();
    expect(screen.getByTestId("workspace-session-item")).toHaveTextContent(
      "Default Session",
    );
  });

  it("keeps the default session visible when shared session loading fails", () => {
    render(
      <RunSidebar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        sessionGroups={[
          {
            label: "TODAY",
            sessions: [
              {
                id: "default-workspace-session",
                title: "Default Session",
                agentName: "finance_agent",
                status: "PENDING",
                timeLabel: "now",
                isLocalShell: true,
                isDefault: true,
              },
            ],
          },
        ]}
        selectedSessionId="default-workspace-session"
        sessionsError="Request failed"
      />,
    );

    expect(screen.getByText("Could not load sessions")).toBeInTheDocument();
    expect(screen.getByTestId("workspace-session-item")).toHaveTextContent(
      "Default Session",
    );
  });
});
