import { checkDuplicateRequestAndStoreRequest } from "../check-duplicate-requests";

describe("checkDuplicateRequestAndStoreRequest", () => {
  beforeEach(() => {
    localStorage.clear();
    jest.spyOn(Date, "now").mockReturnValue(1_000);
  });

  afterEach(() => {
    jest.restoreAllMocks();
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
