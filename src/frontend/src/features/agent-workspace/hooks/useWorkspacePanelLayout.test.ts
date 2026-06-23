import {
  getWorkspaceDrawerPanelWidth,
  getWorkspacePanelResizeWidth,
} from "./useWorkspacePanelLayout";

describe("useWorkspacePanelLayout helpers", () => {
  it("clamps left sidebar resize deltas between configured bounds", () => {
    expect(
      getWorkspacePanelResizeWidth({
        side: "left",
        startWidth: 288,
        startX: 100,
        currentX: 180,
        min: 240,
        max: 420,
      }),
    ).toBe(368);

    expect(
      getWorkspacePanelResizeWidth({
        side: "left",
        startWidth: 288,
        startX: 100,
        currentX: 0,
        min: 240,
        max: 420,
      }),
    ).toBe(240);
  });

  it("inverts right inspector resize deltas and clamps the result", () => {
    expect(
      getWorkspacePanelResizeWidth({
        side: "right",
        startWidth: 360,
        startX: 500,
        currentX: 460,
        min: 280,
        max: 520,
      }),
    ).toBe(400);

    expect(
      getWorkspacePanelResizeWidth({
        side: "right",
        startWidth: 360,
        startX: 500,
        currentX: 700,
        min: 280,
        max: 520,
      }),
    ).toBe(280);
  });

  it("caps drawer panel widths without changing smaller panel sizes", () => {
    expect(getWorkspaceDrawerPanelWidth(288, 360)).toBe(288);
    expect(getWorkspaceDrawerPanelWidth(480, 360)).toBe(360);
  });
});
