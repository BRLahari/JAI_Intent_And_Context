import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { workspaceLightTheme } from "../theme";
import { RunHeader } from "./RunHeader";

describe("RunHeader", () => {
  it("renders new title/chips/path and branch/export/menu actions", () => {
    render(
      <RunHeader run={TEST_AGENT_WORKSPACE_RUN} theme={workspaceLightTheme} />,
    );

    expect(
      screen.getByRole("heading", { name: "Q3 revenue analysis" }),
    ).toBeInTheDocument();
    expect(screen.getByText("run · _8f2c14a")).toBeInTheDocument();
    expect(
      screen.getByText("finance_sql_agent → chart_agent"),
    ).toBeInTheDocument();

    const branchButton = screen.getByRole("button", {
      name: "Branch workspace run",
    });
    const exportButton = screen.getByTestId("workspace-export-button");
    expect(branchButton).toBeInTheDocument();
    expect(exportButton).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open run menu" }),
    ).toBeInTheDocument();
    expect(
      branchButton.querySelector("svg.lucide-git-branch"),
    ).toBeInTheDocument();
    expect(
      exportButton.querySelector("svg.lucide-download"),
    ).toBeInTheDocument();

    [
      "Agentic Workspace",
      "Create run",
      "Toggle layout",
      "Plan",
      "Respond",
    ].forEach((legacyText) => {
      expect(screen.queryByText(legacyText)).not.toBeInTheDocument();
    });
  });

  it("opens the export format menu for persisted runs", () => {
    render(
      <RunHeader run={TEST_AGENT_WORKSPACE_RUN} theme={workspaceLightTheme} />,
    );

    fireEvent.click(screen.getByTestId("workspace-export-button"));

    expect(screen.getByTestId("workspace-export-json")).toHaveTextContent(
      "Export JSON",
    );
    expect(screen.getByTestId("workspace-export-markdown")).toHaveTextContent(
      "Export Markdown",
    );
  });

  it("calls action handlers from the accessible run action buttons", async () => {
    const onBranchRun = jest.fn();
    const onExportRun = jest.fn().mockResolvedValue({
      previewSummary:
        "JSON download prepared · restricted preview markers not shown",
    });
    const onOpenRunMenu = jest.fn();

    render(
      <RunHeader
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onBranchRun={onBranchRun}
        onExportRun={onExportRun}
        onOpenRunMenu={onOpenRunMenu}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Branch workspace run" }),
    );
    fireEvent.click(screen.getByTestId("workspace-export-button"));
    fireEvent.click(screen.getByTestId("workspace-export-json"));
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));

    expect(onBranchRun).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(onExportRun).toHaveBeenCalledWith("json"));
    expect(onOpenRunMenu).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("workspace-export-status")).toHaveTextContent(
      "Export completed",
    );
  });

  it("calls markdown export from the export menu", async () => {
    const onExportRun = jest.fn().mockResolvedValue(undefined);

    render(
      <RunHeader
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onExportRun={onExportRun}
      />,
    );

    fireEvent.click(screen.getByTestId("workspace-export-button"));
    fireEvent.click(screen.getByTestId("workspace-export-markdown"));

    await waitFor(() => expect(onExportRun).toHaveBeenCalledWith("markdown"));
  });

  it("disables export for local shells with a reason", () => {
    render(
      <RunHeader
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        canExport={false}
        exportDisabledReason="Export requires a persisted workspace run."
      />,
    );

    const exportButton = screen.getByTestId("workspace-export-button");
    expect(exportButton).toBeDisabled();
    expect(exportButton).toHaveAttribute(
      "title",
      "Export requires a persisted workspace run.",
    );
    fireEvent.click(exportButton);
    expect(
      screen.queryByTestId("workspace-export-json"),
    ).not.toBeInTheDocument();
  });

  it("shows a safe failure status when export fails", async () => {
    const onExportRun = jest
      .fn()
      .mockRejectedValue(new Error("The export request failed."));

    render(
      <RunHeader
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onExportRun={onExportRun}
      />,
    );

    fireEvent.click(screen.getByTestId("workspace-export-button"));
    fireEvent.click(screen.getByTestId("workspace-export-json"));

    await waitFor(() =>
      expect(screen.getByTestId("workspace-export-status")).toHaveTextContent(
        "Export failed: The export request failed.",
      ),
    );
  });

  it.each([
    ["actionsDisabled", { actionsDisabled: true }],
    ["isBranchingRun", { isBranchingRun: true }],
    ["isExportingRun", { isExportingRun: true }],
    ["isUpdatingRun", { isUpdatingRun: true }],
  ])(
    "disables run actions and prevents callbacks when %s is set",
    (_, props) => {
      const onBranchRun = jest.fn();
      const onExportRun = jest.fn();
      const onOpenRunMenu = jest.fn();

      render(
        <RunHeader
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceLightTheme}
          onBranchRun={onBranchRun}
          onExportRun={onExportRun}
          onOpenRunMenu={onOpenRunMenu}
          {...props}
        />,
      );

      const branchButton = screen.getByRole("button", {
        name: "Branch workspace run",
      });
      const exportButton = screen.getByTestId("workspace-export-button");
      const moreButton = screen.getByRole("button", { name: "Open run menu" });

      expect(branchButton).toBeDisabled();
      expect(exportButton).toBeDisabled();
      expect(moreButton).toBeDisabled();

      fireEvent.click(branchButton);
      fireEvent.click(exportButton);
      fireEvent.click(moreButton);

      expect(onBranchRun).not.toHaveBeenCalled();
      expect(onExportRun).not.toHaveBeenCalled();
      expect(onOpenRunMenu).not.toHaveBeenCalled();
    },
  );
});
