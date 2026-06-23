import {
  getWorkspaceSessionStatusLabel,
  isWorkspaceRunCancellable,
} from "./workspaceRunStatus";

describe("workspaceRunStatus", () => {
  it("marks only pending, running, and blocked runs as cancellable", () => {
    expect(isWorkspaceRunCancellable("PENDING")).toBe(true);
    expect(isWorkspaceRunCancellable("RUNNING")).toBe(true);
    expect(isWorkspaceRunCancellable("BLOCKED")).toBe(true);
    expect(isWorkspaceRunCancellable("COMPLETED")).toBe(false);
    expect(isWorkspaceRunCancellable("FAILED")).toBe(false);
    expect(isWorkspaceRunCancellable(undefined)).toBe(false);
    expect(isWorkspaceRunCancellable(null)).toBe(false);
  });

  it("uses PENDING as the safe sidebar status fallback", () => {
    expect(getWorkspaceSessionStatusLabel("COMPLETED")).toBe("COMPLETED");
    expect(getWorkspaceSessionStatusLabel(null)).toBe("PENDING");
    expect(getWorkspaceSessionStatusLabel(undefined)).toBe("PENDING");
  });
});
