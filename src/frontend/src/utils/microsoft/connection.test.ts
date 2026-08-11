import {
  buildMicrosoftReturnPath,
  getMicrosoftAuthorizedApplications,
  getMicrosoftConnectionEmail,
  getMicrosoftFlowIdFromLocation,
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

  it("extracts Microsoft flow ids from singular /flow paths", () => {
    window.history.pushState({}, "", "/flow/flow-1");

    expect(getMicrosoftFlowIdFromLocation()).toBe("flow-1");
  });

  it("extracts Microsoft flow ids from plural /flows paths", () => {
    window.history.pushState({}, "", "/flows/flow-2");

    expect(getMicrosoftFlowIdFromLocation()).toBe("flow-2");
  });

  it("preserves pathname, query, and hash in Microsoft return paths", () => {
    window.history.pushState(
      {},
      "",
      "/flows/flow-3?tab=playground&slot=default#connections",
    );

    expect(buildMicrosoftReturnPath()).toBe(
      `${window.location.origin}/flows/flow-3?tab=playground&slot=default#connections`,
    );
  });

  it("returns an absolute url so the OAuth callback cannot redirect to the API origin", () => {
    window.history.pushState({}, "", "/flow/flow-4");

    // Regression: a bare path is resolved against whichever origin the browser is on
    // when the callback lands, which is the backend, not the app.
    const returnPath = buildMicrosoftReturnPath();
    expect(returnPath.startsWith("/")).toBe(false);
    expect(new URL(returnPath).pathname).toBe("/flow/flow-4");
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
      return_url: `${window.location.origin}/flow/flow-1`,
    });
  });
});
