import axios from "axios";

const getErrorStringProperty = (error: unknown, property: "code" | "name") =>
  typeof error === "object" &&
  error !== null &&
  property in error &&
  typeof error[property] === "string"
    ? (error[property] as string)
    : undefined;

/**
 * True when a request failed because it was cancelled, not because anything is wrong.
 *
 * A reload tears down in-flight requests, and an aborted request surfaces through axios
 * as a plain failure — "Network Error" among others. Treating that as a real error
 * makes every inspector tab flash a red banner on refresh until the replacement
 * request lands, which reads as an outage rather than as loading.
 */
export const isRequestCancellationError = (error: unknown): boolean => {
  if (axios.isCancel(error)) {
    return true;
  }

  const errorName = getErrorStringProperty(error, "name");
  const errorCode = getErrorStringProperty(error, "code");
  const errorMessage =
    error instanceof Error ? error.message.toLowerCase() : undefined;

  return (
    errorName === "CanceledError" ||
    errorName === "AbortError" ||
    errorCode === "ERR_CANCELED" ||
    errorMessage === "canceled" ||
    errorMessage === "cancelled" ||
    errorMessage === "fetch aborted" ||
    errorMessage === "request aborted" ||
    errorMessage?.includes("aborted") === true
  );
};

/**
 * Narrow a query error to something worth showing the user.
 *
 * Returns null for cancellations, and also while a replacement request is already in
 * flight: a stale error alongside an active refetch is a loading state, not a failure.
 */
export const asDisplayableQueryError = (
  error: unknown,
  { isFetching = false }: { isFetching?: boolean } = {},
): Error | null => {
  if (!error || isRequestCancellationError(error) || isFetching) {
    return null;
  }
  return error instanceof Error ? error : null;
};

/**
 * True when a request never reached the server: the backend was restarting, the machine
 * slept, the network dropped. There is no HTTP status because there was no response.
 *
 * Distinguished from a server error on purpose. A 500 will keep being a 500 however many
 * times it is asked, but an unreachable backend becomes reachable again, so this is the
 * only class of failure worth waiting out.
 */
export const isTransientNetworkError = (error: unknown): boolean => {
  if (isRequestCancellationError(error)) {
    return false;
  }
  // Identified by axios's code alone, never by the message. "Network Error" is a string
  // any thrown Error can carry, and matching on it made every such failure retryable --
  // which turned error-path tests into multi-second waits and hid real assertions behind
  // backoff. The code is set only when a request genuinely got no response.
  return getErrorStringProperty(error, "code") === "ERR_NETWORK";
};

/** Attempts spread over roughly a minute, which outlasts a backend restart. */
const MAX_NETWORK_RETRIES = 8;

/**
 * Retry policy for the inspector's read queries.
 *
 * Without it a backend restart leaves every tab showing "Network Error" for ever: React
 * Query's default three attempts are exhausted within seconds, well before the server is
 * back, and these queries disable refetch-on-focus, so nothing ever asks again. The user
 * is left clicking Retry on each tab in turn.
 *
 * Only unreachable-backend failures are retried. A 4xx or 5xx is surfaced immediately,
 * because repeating it would just delay showing a real problem.
 */
export const retryOnTransientNetworkError = (
  failureCount: number,
  error: unknown,
): boolean => isTransientNetworkError(error) && failureCount < MAX_NETWORK_RETRIES;

/** Backoff capped so recovery stays prompt once the backend is listening again. */
export const transientNetworkRetryDelay = (attemptIndex: number): number =>
  Math.min(1000 * 2 ** attemptIndex, 10_000);
