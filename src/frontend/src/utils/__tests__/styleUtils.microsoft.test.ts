import { SIDEBAR_BUNDLES } from "../styleUtils";

describe("SIDEBAR_BUNDLES Microsoft bundle", () => {
  const microsoftBundles = SIDEBAR_BUNDLES.filter(
    (bundle) => bundle.name === "microsoft",
  );

  it("contains exactly one Microsoft bundle with the expected metadata", () => {
    expect(microsoftBundles).toHaveLength(1);
    expect(microsoftBundles[0]).toEqual({
      display_name: "Microsoft",
      name: "microsoft",
      icon: "Microsoft",
    });
  });

  it("keeps Microsoft immediately after Azure in the sidebar bundle order", () => {
    const azureIndex = SIDEBAR_BUNDLES.findIndex(
      (bundle) => bundle.name === "azure",
    );
    const microsoftIndex = SIDEBAR_BUNDLES.findIndex(
      (bundle) => bundle.name === "microsoft",
    );

    expect(azureIndex).toBeGreaterThanOrEqual(0);
    expect(microsoftIndex).toBe(azureIndex + 1);
  });

  it("does not include duplicate Microsoft bundle entries", () => {
    expect(microsoftBundles).toHaveLength(1);
  });
});
