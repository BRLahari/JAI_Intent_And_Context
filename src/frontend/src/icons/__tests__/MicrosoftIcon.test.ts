import { lazyIconsMapping } from "../lazyIconImports";
import { MicrosoftIcon } from "../Microsoft";

describe("Microsoft icon mapping", () => {
  it("registers Microsoft in the lazy icon map", () => {
    expect(lazyIconsMapping.Microsoft).toBeDefined();
  });

  it("loads MicrosoftIcon through the lazy icon map", async () => {
    const importedIcon = await lazyIconsMapping.Microsoft();

    expect(importedIcon.default).toBe(MicrosoftIcon);
  });
});
