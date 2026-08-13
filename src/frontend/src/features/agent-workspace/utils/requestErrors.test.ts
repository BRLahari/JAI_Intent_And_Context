import {
  asDisplayableQueryError,
  isRequestCancellationError,
  isTransientNetworkError,
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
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

describe("isTransientNetworkError", () => {
  const networkError = () => {
    const error = new Error("Network Error");
    (error as unknown as { code: string }).code = "ERR_NETWORK";
    return error;
  };

  it("recognises an unreachable backend", () => {
    expect(isTransientNetworkError(networkError())).toBe(true);
  });

  it("does not match on the message alone", () => {
    // "Network Error" is a string any thrown Error can carry. Matching it made every
    // such failure retryable, which turned error-path tests into multi-second waits.
    expect(isTransientNetworkError(new Error("Network Error"))).toBe(false);
  });

  it("does not treat a server error as transient", () => {
    // A 500 stays a 500 however many times it is asked; retrying only delays the truth.
    const error = new Error("Request failed with status code 500");
    (error as unknown as { response: unknown }).response = { status: 500 };
    expect(isTransientNetworkError(error)).toBe(false);
  });

  it("does not treat a cancellation as transient", () => {
    const error = new Error("canceled");
    (error as unknown as { code: string }).code = "ERR_CANCELED";
    expect(isTransientNetworkError(error)).toBe(false);
  });

  it("ignores unrelated failures", () => {
    expect(isTransientNetworkError(new Error("something else"))).toBe(false);
    expect(isTransientNetworkError(undefined)).toBe(false);
  });
});

describe("retryOnTransientNetworkError", () => {
  const networkError = () => {
    const error = new Error("Network Error");
    (error as unknown as { code: string }).code = "ERR_NETWORK";
    return error;
  };

  it("keeps retrying an unreachable backend long enough to outlast a restart", () => {
    // React Query's default of three attempts is exhausted within seconds, well before a
    // backend that is still starting comes back, which is what left every tab stuck.
    expect(retryOnTransientNetworkError(0, networkError())).toBe(true);
    expect(retryOnTransientNetworkError(7, networkError())).toBe(true);
  });

  it("gives up eventually rather than retrying for ever", () => {
    expect(retryOnTransientNetworkError(8, networkError())).toBe(false);
  });

  it("never retries a server error", () => {
    const error = new Error("Request failed with status code 500");
    (error as unknown as { response: unknown }).response = { status: 500 };
    expect(retryOnTransientNetworkError(0, error)).toBe(false);
  });

  it("backs off but stays prompt once the backend is listening", () => {
    expect(transientNetworkRetryDelay(0)).toBe(1000);
    expect(transientNetworkRetryDelay(2)).toBe(4000);
    expect(transientNetworkRetryDelay(20)).toBe(10_000);
  });
});
