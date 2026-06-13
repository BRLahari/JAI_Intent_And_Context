import {
  isMicrosoftMissingPermissionResponse,
  sanitizeMicrosoftConnectionObject,
  triggerMicrosoftRefreshPermissions,
} from "./connection";

describe("Microsoft connection helpers", () => {
  it("redacts nested token material", () => {
    expect(
      sanitizeMicrosoftConnectionObject({
        data: { access_token: "x", safe: "ok", header: "Bearer x" },
      }),
    ).toEqual({ data: { safe: "ok" } });
  });

  it("detects and triggers missing permission refresh permissions", () => {
    const trigger = jest.fn();
    window.history.pushState({}, "", "/flow/flow-1");

    const response = {
      error: { code: "MISSING_PERMISSION" },
      metadata: { reconsent_required: true },
    };

    expect(isMicrosoftMissingPermissionResponse(response)).toBe(true);
    expect(triggerMicrosoftRefreshPermissions(response, trigger)).toBe(true);
    expect(trigger).toHaveBeenCalledWith({
      flow_id: "flow-1",
      return_path: "/flow/flow-1",
    });
  });
});
