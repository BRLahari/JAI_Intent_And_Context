import { act, render, screen } from "@testing-library/react";
import { workspaceDarkTheme } from "../theme";
import type { RunStage } from "../types";
import { WorkspaceStagePill } from "./WorkspaceStagePill";

it("fills a stationary tube progressively, pauses, and reserves full fill for DONE", () => {
  jest.useFakeTimers();
  try {
    const stages: RunStage[] = [
      { id: "tool", label: "Tool", status: "ACTIVE" },
    ];
    const { container, rerender } = render(
      <WorkspaceStagePill
        label="Tool"
        stages={stages}
        runStatus="RUNNING"
        theme={workspaceDarkTheme}
      />,
    );
    const fill = () =>
      container.querySelector<HTMLElement>(".workspace-stage-fill")!;
    act(() => {
      jest.advanceTimersByTime(5000);
    });
    const early = Number.parseFloat(fill().style.width);
    expect(early).toBeGreaterThan(0);
    act(() => {
      jest.advanceTimersByTime(20000);
    });
    const later = Number.parseFloat(fill().style.width);
    expect(later).toBeGreaterThan(early);
    expect(later).toBeLessThan(100);
    expect(screen.queryByText("✓")).not.toBeInTheDocument();
    rerender(
      <WorkspaceStagePill
        label="Tool"
        stages={stages}
        runStatus="FAILED"
        theme={workspaceDarkTheme}
      />,
    );
    act(() => {
      jest.advanceTimersByTime(10000);
    });
    expect(Number.parseFloat(fill().style.width)).toBe(later);
    rerender(
      <WorkspaceStagePill
        label="Tool"
        stages={[{ ...stages[0], status: "DONE" }]}
        runStatus="COMPLETED"
        theme={workspaceDarkTheme}
      />,
    );
    expect(fill()).toHaveStyle({ width: "100%" });
    expect(screen.getByText("✓")).toBeInTheDocument();
  } finally {
    jest.useRealTimers();
  }
});

it("tracks task updates, pauses on failure, and completes only when all tasks finish", () => {
  const stages: RunStage[] = [
    { id: "1", label: "Plan", status: "DONE" },
    { id: "2", label: "Intake", status: "ACTIVE" },
  ];
  const { container, rerender } = render(
    <WorkspaceStagePill
      label="Plan"
      stages={stages}
      runStatus="RUNNING"
      theme={workspaceDarkTheme}
    />,
  );
  expect(screen.getByLabelText("Plan stage, active")).toHaveAttribute(
    "aria-current",
    "step",
  );
  expect(container.querySelector(".workspace-stage-fill")).toHaveStyle({
    width: "50%",
  });
  expect(
    container.querySelector(".workspace-stage-liquid"),
  ).toBeInTheDocument();

  rerender(
    <WorkspaceStagePill
      label="Plan"
      stages={stages}
      runStatus="FAILED"
      theme={workspaceDarkTheme}
    />,
  );
  expect(
    container.querySelector(".workspace-stage-liquid"),
  ).not.toBeInTheDocument();
  expect(screen.queryByText("✓")).not.toBeInTheDocument();

  rerender(
    <WorkspaceStagePill
      label="Plan"
      stages={stages.map((stage) => ({ ...stage, status: "DONE" }))}
      runStatus="FAILED"
      theme={workspaceDarkTheme}
    />,
  );
  expect(screen.getByLabelText("Plan stage, done")).toBeInTheDocument();
  expect(screen.getByText("✓")).toBeInTheDocument();
  expect(container.querySelector(".workspace-stage-fill")).toHaveStyle({
    width: "100%",
  });
});

it("leaves unreported stages pending", () => {
  const { container } = render(
    <WorkspaceStagePill
      label="Tool"
      stages={[]}
      runStatus="RUNNING"
      theme={workspaceDarkTheme}
    />,
  );
  expect(screen.getByLabelText("Tool stage, pending")).toBeInTheDocument();
  expect(
    container.querySelector(".workspace-stage-liquid"),
  ).not.toBeInTheDocument();
});
