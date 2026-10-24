import { fireEvent, render, screen } from "@testing-library/react";

import { workspaceLightTheme } from "../theme";
import { InspectorTabs } from "./InspectorTabs";

describe("InspectorTabs", () => {
  it("keeps a visible scrollbar synchronized with the tab strip", () => {
    render(
      <InspectorTabs
        activeTab="overview"
        onTabChange={jest.fn()}
        theme={workspaceLightTheme}
      />,
    );
    const strip = screen.getByLabelText("Scroll inspector tabs");
    Object.defineProperties(strip, {
      scrollWidth: { value: 800 },
      clientWidth: { value: 300 },
    });
    fireEvent.scroll(strip);
    const scrollbar = screen.getByRole("slider", {
      name: "Inspector tabs horizontal scrollbar",
    });
    expect(scrollbar).toBeVisible();
    expect(scrollbar).toHaveAttribute("max", "500");
    fireEvent.change(scrollbar, { target: { value: "200" } });
    expect(strip.scrollLeft).toBe(200);
    strip.scrollLeft = 350;
    fireEvent.scroll(strip);
    expect(scrollbar).toHaveValue("350");
  });

  it("cancels wheel scrolling only when the tab strip can move, and removes its listener", () => {
    const { unmount } = render(
      <InspectorTabs
        activeTab="overview"
        onTabChange={jest.fn()}
        theme={workspaceLightTheme}
      />,
    );
    const strip = screen.getByRole("tablist").parentElement!;
    Object.defineProperties(strip, {
      scrollWidth: { value: 500 },
      clientWidth: { value: 200 },
    });
    const wheel = (deltaY: number, ctrlKey = false) => {
      const event = new WheelEvent("wheel", {
        deltaY,
        ctrlKey,
        bubbles: true,
        cancelable: true,
      });
      strip.dispatchEvent(event);
      return event;
    };
    expect(wheel(50).defaultPrevented).toBe(true);
    expect(strip.scrollLeft).toBe(50);
    expect(wheel(50, true).defaultPrevented).toBe(false);
    expect(strip.scrollLeft).toBe(50);
    wheel(500);
    expect(strip.scrollLeft).toBe(300);
    expect(wheel(50).defaultPrevented).toBe(false);
    unmount();
    expect(wheel(-50).defaultPrevented).toBe(false);
    expect(strip.scrollLeft).toBe(300);
  });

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
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      "Overview",
      "Evidence",
      "Trace",
      "Ops",
      "Guardrails",
      "Memory",
    ]);
    const strip = screen.getByLabelText("Scroll inspector tabs");
    const scrollBy = jest.fn();
    Object.defineProperty(strip, "scrollBy", { value: scrollBy });
    fireEvent.click(screen.getByRole("button", { name: "Scroll tabs right" }));
    expect(scrollBy).toHaveBeenLastCalledWith({
      left: 180,
      behavior: "smooth",
    });
    fireEvent.click(screen.getByRole("button", { name: "Scroll tabs left" }));
    expect(scrollBy).toHaveBeenLastCalledWith({
      left: -180,
      behavior: "smooth",
    });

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
