import {
  asDisplayableQueryError,
  isRequestCancellationError,
} from "./requestErrors";

describe("isRequestCancellationError", () => {
  it.each([
    [
      "CanceledError by name",
      Object.assign(new Error("boom"), { name: "CanceledError" }),
    ],
    [
      "AbortError by name",
      Object.assign(new Error("boom"), { name: "AbortError" }),
    ],
    [
      "ERR_CANCELED by code",
      Object.assign(new Error("boom"), { code: "ERR_CANCELED" }),
    ],
    ["canceled message", new Error("canceled")],
    ["aborted message", new Error("The operation was aborted")],
  ])("treats %s as a cancellation", (_label, error) => {
    expect(isRequestCancellationError(error)).toBe(true);
  });

  it("does not treat a genuine failure as a cancellation", () => {
    expect(
      isRequestCancellationError(
        new Error("Request failed with status code 500"),
      ),
    ).toBe(false);
  });
});

describe("asDisplayableQueryError", () => {
  it("hides cancellations so a reload does not flash an error banner", () => {
    // Reloading tears down in-flight requests. Rendering that as an error made every
    // inspector tab show "Network Error" until the replacement request landed.
    const cancelled = Object.assign(new Error("Network Error"), {
      code: "ERR_CANCELED",
    });
    expect(asDisplayableQueryError(cancelled)).toBeNull();
  });

  it("hides a stale error while a replacement request is in flight", () => {
    // An error next to an active refetch is a loading state, not a failure.
    expect(
      asDisplayableQueryError(new Error("Request failed"), {
        isFetching: true,
      }),
    ).toBeNull();
  });

  it("still surfaces a real failure once fetching has settled", () => {
    const failure = new Error("Request failed with status code 500");
    expect(asDisplayableQueryError(failure, { isFetching: false })).toBe(
      failure,
    );
  });

  it("returns null for absent or non-Error values", () => {
    expect(asDisplayableQueryError(null)).toBeNull();
    expect(asDisplayableQueryError(undefined)).toBeNull();
    expect(asDisplayableQueryError("a string failure")).toBeNull();
  });
});
