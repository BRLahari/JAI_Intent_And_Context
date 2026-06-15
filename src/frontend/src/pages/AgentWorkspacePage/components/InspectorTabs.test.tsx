import { render, screen } from "@testing-library/react";

import { workspaceLightTheme } from "../theme";
import { InspectorTabs } from "./InspectorTabs";

describe("InspectorTabs", () => {
  it("shows the visible inspector tabs, selects overview, and renders orange guardrails dot", () => {
    render(
      <InspectorTabs
        activeTab="overview"
        onTabChange={jest.fn()}
        theme={workspaceLightTheme}
        tabDots={{ guardrails: true }}
      />,
    );

    expect(
      screen.getByRole("tablist", { name: "Run inspector tabs" }),
    ).toBeInTheDocument();

    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(6);

    const overviewTab = screen.getByRole("tab", { name: "Overview" });
    expect(overviewTab).toHaveAttribute("aria-selected", "true");
    expect(overviewTab).toHaveAttribute(
      "aria-controls",
      "run-inspector-panel-overview",
    );
    expect(screen.getByRole("tab", { name: "Guardrails" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Evidence" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Trace" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Memory" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Ops" })).toBeInTheDocument();

    const guardrailsDot = screen.getByTestId("inspector-tab-dot-guardrails");
    expect(guardrailsDot).toBeInTheDocument();
    expect(guardrailsDot).toHaveStyle({ backgroundColor: "rgb(249, 115, 22)" });
    expect(
      screen.queryByTestId("inspector-tab-dot-evidence"),
    ).not.toBeInTheDocument();
  });

  it("renders error-colored dots for non-guardrails tabs from tabDots props", () => {
    render(
      <InspectorTabs
        activeTab="overview"
        onTabChange={jest.fn()}
        theme={workspaceLightTheme}
        tabDots={{ evidence: true, memory: true }}
      />,
    );

    expect(screen.getByTestId("inspector-tab-dot-evidence")).toHaveStyle({
      backgroundColor: workspaceLightTheme.error,
    });
    expect(screen.getByTestId("inspector-tab-dot-memory")).toHaveStyle({
      backgroundColor: workspaceLightTheme.error,
    });
    expect(
      screen.queryByTestId("inspector-tab-dot-guardrails"),
    ).not.toBeInTheDocument();
  });
});
