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
