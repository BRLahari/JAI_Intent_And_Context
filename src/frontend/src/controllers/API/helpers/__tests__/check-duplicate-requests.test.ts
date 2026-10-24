import { checkDuplicateRequestAndStoreRequest } from "../check-duplicate-requests";

describe("checkDuplicateRequestAndStoreRequest", () => {
  beforeEach(() => {
    localStorage.clear();
    jest.spyOn(Date, "now").mockReturnValue(1_000);
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("allows repeated shared conversation refreshes after stream events", () => {
    const config = {
      url: "/api/v1/monitor/messages/shared",
      method: "get",
      params: { source_flow_id: "flow-1", session_id: "session-1" },
    };
    checkDuplicateRequestAndStoreRequest(config);
    expect(() => checkDuplicateRequestAndStoreRequest(config)).not.toThrow();
  });

  it("continues to reject duplicate GETs for unrelated endpoints", () => {
    const config = { url: "/api/v1/example", method: "get" };
    checkDuplicateRequestAndStoreRequest(config);
    expect(() => checkDuplicateRequestAndStoreRequest(config)).toThrow(
      "Duplicate request",
    );
  });

  it("allows duplicate workspace run message GETs inside the legacy duplicate window", () => {
    localStorage.setItem(
      "lastUrlCalled",
      "/api/v1/workspace/runs/run-1/messages",
    );
    localStorage.setItem("lastMethodCalled", "get");
    localStorage.setItem("lastRequestTime", "800");
    localStorage.setItem("lastCurrentUrl", window.location.pathname);

    expect(() =>
      checkDuplicateRequestAndStoreRequest({
        url: "/api/v1/workspace/runs/run-1/messages",
        method: "get",
      }),
    ).not.toThrow();

    expect(localStorage.getItem("lastUrlCalled")).toBe(
      "/api/v1/workspace/runs/run-1/messages",
    );
    expect(localStorage.getItem("lastRequestTime")).toBe("1000");
  });
});
