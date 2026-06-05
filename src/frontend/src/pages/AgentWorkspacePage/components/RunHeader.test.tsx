import { fireEvent, render, screen } from "@testing-library/react";
import { MOCK_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { workspaceLightTheme } from "../theme";
import { RunHeader } from "./RunHeader";

describe("RunHeader", () => {
  it("renders new title/chips/path and branch/export/menu actions", () => {
    render(
      <RunHeader run={MOCK_AGENT_WORKSPACE_RUN} theme={workspaceLightTheme} />,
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
    const exportButton = screen.getByRole("button", {
      name: "Export workspace run",
    });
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

  it("calls action handlers from the accessible run action buttons", () => {
    const onBranchRun = jest.fn();
    const onExportRun = jest.fn();
    const onOpenRunMenu = jest.fn();

    render(
      <RunHeader
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceLightTheme}
        onBranchRun={onBranchRun}
        onExportRun={onExportRun}
        onOpenRunMenu={onOpenRunMenu}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Branch workspace run" }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Export workspace run" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));

    expect(onBranchRun).toHaveBeenCalledTimes(1);
    expect(onExportRun).toHaveBeenCalledTimes(1);
    expect(onOpenRunMenu).toHaveBeenCalledTimes(1);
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
          run={MOCK_AGENT_WORKSPACE_RUN}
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
      const exportButton = screen.getByRole("button", {
        name: "Export workspace run",
      });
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
