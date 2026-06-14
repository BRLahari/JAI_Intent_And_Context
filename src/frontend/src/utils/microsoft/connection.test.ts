import {
  getMicrosoftAuthorizedApplications,
  getMicrosoftConnectionEmail,
  isMicrosoftConnectionConnected,
  isMicrosoftMissingPermissionResponse,
  sanitizeMicrosoftConnectionObject,
  triggerMicrosoftRefreshPermissions,
} from "./connection";

describe("Microsoft connection helpers", () => {
  it("redacts root and nested token material", () => {
    expect(
      sanitizeMicrosoftConnectionObject({
        access_token: "root-token",
        data: { access_token: "x", safe: "ok", header: "Bearer x" },
      }),
    ).toEqual({ data: { safe: "ok" } });
  });

  it("supports flat and nested connection status fields", () => {
    expect(
      isMicrosoftConnectionConnected({
        status: "active",
        connection_id: "connection-1",
      }),
    ).toBe(true);
    expect(isMicrosoftConnectionConnected({ data: { connected: true } })).toBe(
      true,
    );
    expect(getMicrosoftConnectionEmail({ email: "root@example.com" })).toBe(
      "root@example.com",
    );
    expect(
      getMicrosoftAuthorizedApplications({ applications: ["power_bi"] }),
    ).toEqual(["Power BI"]);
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
      return_url: "/flow/flow-1",
    });
  });
});
