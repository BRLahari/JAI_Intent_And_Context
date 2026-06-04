import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace/use-get-run-messages";

import { RunHeader } from "../components/RunHeader";
import { RunInspectorPanel } from "../components/RunInspectorPanel";
import { RunMainPanel } from "../components/RunMainPanel";
import { WorkspaceTopBar } from "../components/WorkspaceTopBar";
import { MOCK_AGENT_WORKSPACE_RUN, WORKSPACE_TAB_LABELS } from "../constants";
import { workspaceDarkTheme } from "../theme";
import type { WorkspaceTab } from "../types";

const MAIN_PANEL_PLACEHOLDER_COPY: Record<
  Exclude<WorkspaceTab, "overview">,
  string
> = {
  guardrails: "Guardrails panel is ready for run safety checks.",
  evidence:
    "Evidence panel will show citations and supporting context when available.",
  trace: "Trace panel will show execution details when events are available.",
  memory:
    "Memory panel will show retained context when this run records memory.",
  ops: "Ops panel will show runtime and operational signals when available.",
};

const INSPECTOR_CONTENT_BY_TAB: Record<WorkspaceTab, RegExp> = {
  overview: /current run/i,
  guardrails: /prompt security center/i,
  evidence: /provenance summary/i,
  trace: /trace · stage timeline/i,
  memory: /memory ledger/i,
  ops: /eval health/i,
};

const CONVERSATION_USER_PROMPT =
  /Assess Q3 revenue risk by product line and draft leadership brief\./i;
const CONVERSATION_RESULT_SUMMARY =
  /Q3 revenue increased 8\.4% overall versus Q2/i;

const RUN_MESSAGES: WorkspaceRunMessageRead[] = [
  {
    id: "message-user-q3-risk",
    sessionId: "session-q3-revenue",
    timestamp: "2026-01-03T12:03:00Z",
    actor: "user",
    sender: "user",
    senderName: "You",
    text: "Assess Q3 revenue risk by product line and draft leadership brief.",
    files: [],
    error: false,
    edit: false,
    category: "message",
    contentBlocks: [],
  },
  {
    id: "message-assistant-q3-risk",
    sessionId: "session-q3-revenue",
    timestamp: "2026-01-03T12:04:00Z",
    actor: "assistant",
    sender: "assistant",
    senderName: MOCK_AGENT_WORKSPACE_RUN.agentName,
    text: "Q3 revenue increased 8.4% overall versus Q2, led by Enterprise and Mid-Market growth.",
    files: [],
    error: false,
    edit: false,
    category: "answer",
    contentBlocks: [],
  },
];

function SynchronizedWorkspaceHarness() {
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("overview");

  return (
    <div>
      <section aria-label="Main panel">
        <RunMainPanel
          activeTab={activeTab}
          onTabChange={setActiveTab}
          run={MOCK_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
          messages={RUN_MESSAGES}
        />
      </section>
      <section aria-label="Inspector panel">
        <RunInspectorPanel
          activeTab={activeTab}
          onTabChange={setActiveTab}
          run={MOCK_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
        />
      </section>
    </div>
  );
}

describe("Agent workspace header and tabs", () => {
  it("WorkspaceTopBar renders run context and stage chips without logo", () => {
    render(
      <WorkspaceTopBar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );
    expect(screen.queryByText(/jai/i)).not.toBeInTheDocument();
    expect(screen.getByText("PROD · us-east-1")).toBeInTheDocument();
    expect(screen.getByText("finance_ro")).toBeInTheDocument();
    expect(screen.getByText("tenant: acme")).toBeInTheDocument();
  });

  it("RunHeader is compact and keeps key controls", () => {
    render(
      <RunHeader run={MOCK_AGENT_WORKSPACE_RUN} theme={workspaceDarkTheme} />,
    );
    expect(
      screen.getByRole("heading", { name: MOCK_AGENT_WORKSPACE_RUN.title }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Branch" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export" })).toBeInTheDocument();
  });

  it("RunMainPanel renders workspace tabs for a run and shows overview conversation content", () => {
    render(
      <RunMainPanel
        activeTab="overview"
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={RUN_MESSAGES}
      />,
    );

    for (const tabLabel of Object.values(WORKSPACE_TAB_LABELS)) {
      expect(screen.getByRole("tab", { name: tabLabel })).toBeInTheDocument();
    }

    expect(screen.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(screen.getByText(CONVERSATION_RESULT_SUMMARY)).toBeInTheDocument();
    expect(screen.getAllByTestId("workspace-message")).toHaveLength(2);
  });

  it.each([
    ["guardrails", MAIN_PANEL_PLACEHOLDER_COPY.guardrails],
    ["evidence", MAIN_PANEL_PLACEHOLDER_COPY.evidence],
    ["trace", MAIN_PANEL_PLACEHOLDER_COPY.trace],
    ["memory", MAIN_PANEL_PLACEHOLDER_COPY.memory],
    ["ops", MAIN_PANEL_PLACEHOLDER_COPY.ops],
  ] satisfies [Exclude<WorkspaceTab, "overview">, string][])(
    "RunMainPanel renders %s placeholder content instead of the overview conversation",
    (activeTab, placeholderText) => {
      render(
        <RunMainPanel
          activeTab={activeTab}
          run={MOCK_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
          messages={RUN_MESSAGES}
        />,
      );

      expect(screen.getByText(placeholderText)).toBeInTheDocument();
      expect(
        screen.queryByText(CONVERSATION_USER_PROMPT),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByText(CONVERSATION_RESULT_SUMMARY),
      ).not.toBeInTheDocument();
    },
  );

  it("Inspector panel tabs remain unchanged", () => {
    render(
      <RunInspectorPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );
    expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Guardrails" })).toBeInTheDocument();
  });

  it("keeps MainPanel and InspectorPanel tab state synchronized", async () => {
    const user = userEvent.setup();
    render(<SynchronizedWorkspaceHarness />);

    const mainPanel = screen.getByRole("region", { name: "Main panel" });
    const inspectorPanel = screen.getByRole("region", {
      name: "Inspector panel",
    });
    const main = within(mainPanel);
    const inspector = within(inspectorPanel);

    expect(main.getByRole("tab", { name: "Overview" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(inspector.getByRole("tab", { name: "Overview" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(main.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(
      inspector.getByText(INSPECTOR_CONTENT_BY_TAB.overview),
    ).toBeInTheDocument();

    await user.click(main.getByRole("tab", { name: "Guardrails" }));

    expect(main.getByRole("tab", { name: "Guardrails" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(inspector.getByRole("tab", { name: "Guardrails" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(
      main.getByText(MAIN_PANEL_PLACEHOLDER_COPY.guardrails),
    ).toBeInTheDocument();
    expect(
      inspector.getByText(INSPECTOR_CONTENT_BY_TAB.guardrails),
    ).toBeInTheDocument();
    expect(main.queryByText(CONVERSATION_USER_PROMPT)).not.toBeInTheDocument();

    await user.click(inspector.getByRole("tab", { name: "Evidence" }));

    expect(main.getByRole("tab", { name: "Evidence" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(inspector.getByRole("tab", { name: "Evidence" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(
      main.getByText(MAIN_PANEL_PLACEHOLDER_COPY.evidence),
    ).toBeInTheDocument();
    expect(
      inspector.getByText(INSPECTOR_CONTENT_BY_TAB.evidence),
    ).toBeInTheDocument();
    expect(main.queryByText(CONVERSATION_USER_PROMPT)).not.toBeInTheDocument();
  });

  it("preserves the empty local-session composer without run header or workspace tabs", () => {
    render(<RunMainPanel theme={workspaceDarkTheme} />);

    expect(
      screen.queryByRole("heading", { name: MOCK_AGENT_WORKSPACE_RUN.title }),
    ).not.toBeInTheDocument();
    for (const tabLabel of Object.values(WORKSPACE_TAB_LABELS)) {
      expect(
        screen.queryByRole("tab", { name: tabLabel }),
      ).not.toBeInTheDocument();
    }
    expect(screen.getByText("Local session")).toBeInTheDocument();
    expect(screen.getByText("Default Session")).toBeInTheDocument();
    expect(screen.getByTestId("workspace-prompt-input")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "⚙ agent" })).toBeInTheDocument();
  });
});
